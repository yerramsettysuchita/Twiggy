"use client"
/**
 * Genie: streaming chat over SSE (POST /api/genie/chat), with every MCP tool call shown in a readable trace.
 * The cart is shared with the storefront: after any cart tool, the storefront's cart refreshes.
 * Ordering needs the user's own Confirm (action "confirm"); the decision lives in the backend, not here.
 * Voice (D4, voice.tsx): the mic sends what was said as a normal message; after a spoken request Genie reads its
 * reply back, and reads the cart back when a bill is waiting. A spoken yes is sent only while a bill is waiting.
 */
import { useEffect, useRef, useState } from "react"
import Link from "next/link"
import { ArrowUp, Ban, Mic, Square, Bike, BookOpen, CheckCircle2, ChevronDown, Package, Receipt, Search, ShieldCheck, ShoppingBag, Shuffle, Sparkles, Wrench, X } from "lucide-react"
import { Button, IconButton, Spinner } from "@/components/ds/button"
import { Chip } from "@/components/ds/chip"
import { API_URL, getToken, type Order, type Preview } from "@/lib/api/client"
import { useCart } from "@/lib/cart"
import { useSession } from "@/lib/session"
import { cn, inr, rupees } from "@/lib/utils"
import { BillTable } from "./cart-sheet"
import { isBareYes, readBack, speak, stopSpeaking, useSpeechInput } from "./voice"

type Trace = { name: string; args?: unknown; ok?: boolean; summary?: string; blocked?: boolean; reason?: string }
type Ask = { kind: string; question: string; options: string[] }
/** Genie's own preview event (backend/app/agent/genie.py _preview_state): the full bill, plus whether placing it
 *  needs a second yes (needs_ack) and why. Not the REST Preview shape. */
type GeniePreview = {
  restaurant_name: string
  items: { dish_id: string; name: string; quantity: number; line_total: number }[]
  bill: Preview["bill"]
  total: number
  needs_ack: boolean
  reasons: string[]
}
type Msg =
  | { role: "user"; text: string }
  | { role: "genie"; text: string; trace: Trace[]; ask?: Ask; preview?: GeniePreview; order?: Order; error?: string; done?: boolean
      live?: { stage: string; text: string }[] }

const CART_TOOLS = new Set(["add_to_cart", "update_cart_item", "preview_order", "place_order", "cancel_order", "suggest_swap",
  "reorder_eatlist"])
const TOOL_LABEL: Record<string, string> = {
  search_restaurants: "Searched restaurants", get_menu: "Read a menu", add_to_cart: "Added to cart",
  update_cart_item: "Changed the cart", view_cart: "Checked the cart", preview_order: "Prepared the bill",
  place_order: "Placed the order", track_order: "Checked the order", cancel_order: "Cancelled the order",
  suggest_swap: "Looked for a swap", order_history: "Read past orders", explain_bill: "Explained the bill", suggest_for_mood: "Found picks for your mood",
  report_issue: "Reported a problem", list_eatlists: "Read your eatlists", save_eatlist: "Saved an eatlist",
  reorder_eatlist: "Refilled the cart from an eatlist",
}

const SUGGESTIONS = ["Something veg under ₹300", "Paneer biryani for two", "Fastest dinner near me", "Kuch spicy chahiye"]

/** Parse one SSE block ("event: x\ndata: {...}") into {event, ...data}. */
function parseBlock(block: string): Record<string, unknown> | null {
  let event = ""
  let data = ""
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim()
    else if (line.startsWith("data:")) data += line.slice(5).trim()
  }
  if (!event) return null
  try {
    return { event, ...(data ? JSON.parse(data) : {}) }
  } catch {
    return null
  }
}

export function GeniePanel({ onClose, className }: { onClose?: () => void; className?: string }) {
  const { profile } = useSession()
  const { refresh } = useCart()
  const [msgs, setMsgs] = useState<Msg[]>([])
  const [input, setInput] = useState("")
  const [busy, setBusy] = useState(false)
  const conv = useRef<string | null>(null)
  const scroller = useRef<HTMLDivElement>(null)
  // voice: was this turn spoken, and what it produced, so the answer can be read back when it ends
  const spoken = useRef(false)
  const heard = useRef<{ text: string; preview?: GeniePreview; order?: boolean }>({ text: "" })
  const [voiceNote, setVoiceNote] = useState<string | null>(null)

  useEffect(() => {
    conv.current = sessionStorage.getItem("twiggy.genie.conv")
  }, [])
  // G3: after an order is placed here, follow its status and push short lines into the chat.
  // The updates stream reads the conversation's saved state, and the server saves it only after the turn's last
  // event, just before it closes the chat stream. So the order id waits in `placed` until that stream has ended.
  const [following, setFollowing] = useState<string | null>(null)
  const placed = useRef<string | null>(null)
  useEffect(() => {
    if (!following || !conv.current) return
    const ctrl = new AbortController()
    const orderId = following
    function addLine(ev: Record<string, unknown>) {
      const stage = String(ev.stage ?? ev.status ?? "")
      const text = inr(String(ev.message ?? ""))
      setMsgs((all) => all.map((m) => {
        if (m.role !== "genie" || m.order?.order_id !== orderId) return m
        const live = [...(m.live ?? [])]
        // a new stage adds a line; the same stage (rider moving, ETA shrinking) updates the last one
        if (live.length && live[live.length - 1].stage === stage) live[live.length - 1] = { stage, text }
        else live.push({ stage, text })
        return { ...m, live }
      }))
    }
    async function connect(attempt: number): Promise<void> {
      try {
        const res = await fetch(`${API_URL}/api/genie/conversations/${conv.current}/updates?interval=2`, {
          headers: { Authorization: `Bearer ${getToken()}`, Accept: "text/event-stream" }, signal: ctrl.signal,
        })
        if (!res.ok || !res.body) return
        const reader = res.body.getReader()
        const decoder = new TextDecoder()
        let buffer = ""
        for (;;) {
          const { value, done } = await reader.read()
          if (done) break
          buffer += decoder.decode(value, { stream: true })
          const blocks = buffer.split("\n\n")
          buffer = blocks.pop() ?? ""
          for (const b of blocks) {
            const ev = parseBlock(b)
            if (ev?.event === "update" && ev.order_id === orderId) addLine(ev)
            if (ev?.event === "end" && ev.reason === "no_orders_in_this_conversation" && attempt === 0) {
              // safety net: the turn's state was not saved yet; look once more
              await new Promise((r) => setTimeout(r, 1500))
              if (!ctrl.signal.aborted) return connect(1)
              return
            }
            if (ev?.event === "end" || ev?.event === "error") return
          }
        }
      } catch {
        // aborted or offline: the order page still has the full live tracker
      }
    }
    void connect(0)
    return () => ctrl.abort()
  }, [following])
  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" })
  }, [msgs])

  function patchLast(fn: (m: Extract<Msg, { role: "genie" }>) => void) {
    setMsgs((all) => {
      const copy = [...all]
      const last = copy[copy.length - 1]
      if (last?.role === "genie") {
        const m = { ...last, trace: [...last.trace] }
        fn(m)
        copy[copy.length - 1] = m
      }
      return copy
    })
  }

  async function send(text: string, action?: "confirm", viaVoice = false) {
    if (busy || (!text.trim() && !action)) return
    spoken.current = viaVoice
    heard.current = { text: "" }
    if (!viaVoice) stopSpeaking()
    setVoiceNote(null)
    setBusy(true)
    setInput("")
    setMsgs((m) => [...m, { role: "user", text: action ? "Yes, place it" : text }, { role: "genie", text: "", trace: [] }])
    try {
      const res = await fetch(`${API_URL}/api/genie/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${getToken()}` },
        body: JSON.stringify({ message: action ? "yes" : text, conversation_id: conv.current, action: action ?? null }),
      })
      if (res.status === 429) {
        patchLast((m) => (m.error = `Genie is busy for you right now. Try again in ${res.headers.get("Retry-After") ?? "a few"} seconds.`))
        return
      }
      if (!res.ok || !res.body) {
        patchLast((m) => (m.error = "Genie could not answer. Your cart is unchanged."))
        return
      }
      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ""
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const blocks = buffer.split("\n\n")
        buffer = blocks.pop() ?? ""
        for (const b of blocks) {
          const ev = parseBlock(b)
          if (ev) handle(ev)
        }
      }
    } catch {
      patchLast((m) => (m.error = "Connection lost. Your cart is unchanged; try again."))
    } finally {
      setBusy(false)
      patchLast((m) => (m.done = true))
      void refresh()
      if (placed.current) {
        setFollowing(placed.current) // the turn's stream has closed, so the order is saved in the conversation
        placed.current = null
      }
      if (spoken.current) {
        const h = heard.current
        const hinglish = /haan bolein|batayein|aapka|kijiye|nahi/i.test(h.text)
        speak(h.preview && !h.order ? readBack(h.preview, hinglish) : h.text)
      }
    }
  }

  // a bill is on screen and waiting for the user's yes (the last Genie message, finished, not yet placed)
  const lastMsg = msgs[msgs.length - 1]
  const billWaiting = lastMsg?.role === "genie" && !!lastMsg.preview && !lastMsg.order && !!lastMsg.done

  function onSpoken(text: string) {
    if (isBareYes(text) && !billWaiting) {
      // a spoken "haan" counts only after the cart has been read back; nothing is sent
      const msg = "There is no bill waiting for a yes yet. Ask for a dish first; I will read the cart back, then say haan."
      setVoiceNote(msg)
      speak(msg)
      return
    }
    void send(text, undefined, true)
  }
  const voice = useSpeechInput(onSpoken)

  function handle(ev: Record<string, unknown>) {
    switch (ev.event) {
      case "meta":
        if (ev.conversation_id) {
          conv.current = String(ev.conversation_id)
          sessionStorage.setItem("twiggy.genie.conv", conv.current)
        }
        break
      case "token":
        heard.current.text += String(ev.text ?? "")
        patchLast((m) => (m.text += String(ev.text ?? "")))
        break
      case "tool_call":
        patchLast((m) => m.trace.push({ name: String(ev.name), args: ev.args }))
        break
      case "tool_result":
        patchLast((m) => {
          const t = [...m.trace].reverse().find((x) => x.name === ev.name && x.ok === undefined)
          if (t) Object.assign(t, { ok: Boolean(ev.ok), summary: ev.summary as string, blocked: Boolean(ev.blocked), reason: ev.blocked_reason as string })
        })
        if (CART_TOOLS.has(String(ev.name)) && ev.ok) void refresh()
        break
      case "ask":
        patchLast((m) => (m.ask = { kind: String(ev.kind), question: String(ev.question), options: (ev.options as string[]) ?? [] }))
        break
      case "preview":
        heard.current.preview = ev.preview as GeniePreview
        patchLast((m) => (m.preview = ev.preview as GeniePreview))
        break
      case "order":
        heard.current.order = true
        patchLast((m) => (m.order = ev.order as Order))
        placed.current = (ev.order as Order).order_id // followed once the turn ends (see `placed`)
        void refresh()
        break
      case "error":
        patchLast((m) => (m.error = inr(String(ev.message ?? "Something went wrong."))))
        break
    }
  }

  const last = msgs[msgs.length - 1]
  return (
    <section aria-label="Genie, your food assistant" className={cn("flex h-full flex-col bg-white", className)}>
      <header className="flex items-center gap-3 border-b border-hairline px-fib2 py-3">
        <GenieMark />
        <div className="min-w-0 flex-1">
          <h2 className="type-headline">Genie</h2>
          <p className="truncate type-caption text-ink-2">
            Checks every dish against your {profile?.diet ?? "diet"}
            {profile?.allergens?.length ? ` and ${profile.allergens.length} allergen${profile.allergens.length > 1 ? "s" : ""}` : ""}. Orders only after your yes.
          </p>
        </div>
        {onClose && <IconButton label="Close Genie" size="sm" variant="secondary" onClick={onClose}><X /></IconButton>}
      </header>

      <div ref={scroller} className="flex-1 space-y-fib3 overflow-y-auto overscroll-contain px-fib2 py-fib3" aria-live="polite">
        {!msgs.length && (
          <div className="flex flex-col items-center gap-fib2 pt-fib4 text-center">
            <GenieMark size="lg" />
            <p className="type-section">What are you hungry for?</p>
            <p className="max-w-xs type-subhead text-ink-2">Ask in English or Hinglish, typed or spoken. Genie searches, fills your cart and shows the bill; you say yes.</p>
            <div className="flex flex-wrap justify-center gap-2 pt-1">
              {SUGGESTIONS.map((s) => <Chip key={s} onClick={() => send(s)} aria-pressed={undefined}>{s}</Chip>)}
            </div>
          </div>
        )}
        {msgs.map((m, i) =>
          m.role === "user" ? (
            <p key={i} className="ml-auto w-fit max-w-[82%] rounded-[20px] rounded-br-[6px] bg-accent-600 px-4 py-2.5 type-subhead text-white">{m.text}</p>
          ) : (
            <div key={i} className="flex gap-2">
              <GenieMark size="sm" />
              <div className="min-w-0 max-w-[88%] flex-1 space-y-2">
                {m.trace.length > 0 && <TraceList trace={m.trace} />}
                {m.text && (
                  <p className="w-fit max-w-full whitespace-pre-wrap rounded-[20px] rounded-tl-[6px] bg-surface px-4 py-2.5 type-subhead text-ink">{inr(m.text)}</p>
                )}
                {!m.text && !m.done && !m.error && <Typing />}
                {m.preview && (
                  <ConfirmCard preview={m.preview} order={m.order}
                               canConfirm={i === msgs.length - 1 && !!m.done && !m.order}
                               onConfirm={() => send("", "confirm")} />
                )}
                {m.order && (
                  <div className="flex items-start gap-2.5 rounded-[16px] bg-veg-tint px-4 py-3 type-subhead text-veg">
                    <CheckCircle2 className="mt-0.5 size-5 shrink-0" aria-hidden />
                    <p>
                      Order #{m.order.order_id} placed: {rupees(m.order.bill.total)}, pay on delivery.{" "}
                      <Link href={`/orders/${m.order.order_id}`} className="font-semibold underline underline-offset-2">Track it live</Link>
                    </p>
                  </div>
                )}
                {m.live && m.live.length > 0 && (
                  <ol aria-label="Live order updates" className="space-y-1.5">
                    {m.live.map((l, k) => (
                      <li key={k} className="flex w-fit max-w-full items-start gap-2 rounded-[20px] rounded-tl-[6px] bg-surface px-4 py-2.5 type-subhead text-ink">
                        <Bike className="mt-0.5 size-4 shrink-0 text-ink-2" aria-hidden />
                        <span>{l.text}</span>
                      </li>
                    ))}
                  </ol>
                )}
                {m.ask && m.ask.kind !== "confirm" && i === msgs.length - 1 && m.done && (
                  <div className="flex flex-wrap gap-2">
                    {m.ask.options.map((o) => <Chip key={o} onClick={() => send(o)} aria-pressed={undefined}>{o}</Chip>)}
                  </div>
                )}
                {m.error && <p role="alert" className="rounded-[16px] bg-blocked-tint px-4 py-3 type-subhead text-blocked">{m.error}</p>}
              </div>
            </div>
          ),
        )}
      </div>

      <form className="border-t border-hairline p-3" onSubmit={(e) => { e.preventDefault(); void send(input) }}>
        {(voice.listening || voice.error || voiceNote) && (
          <p role="status" className={cn("mb-2 px-2 type-caption", voice.error ? "text-blocked" : "text-ink-2")}>
            {voice.listening ? (voice.interim ? <>Heard: &ldquo;{voice.interim}&rdquo;</> : "Listening. Speak in English or Hinglish.")
              : voice.error ?? voiceNote}
          </p>
        )}
        <div className="flex items-center gap-1 rounded-full bg-surface p-1 pl-4 ring-accent-600 transition-[box-shadow] focus-within:bg-white focus-within:ring-2">
          <label htmlFor="genie-input" className="sr-only">Message Genie</label>
          <input id="genie-input" value={input} onChange={(e) => setInput(e.target.value)} disabled={!profile}
                 placeholder={profile ? "Ask for a dish, a cuisine or a budget" : "Choose your diet first"}
                 className="h-11 min-w-0 flex-1 bg-transparent type-subhead outline-none placeholder:text-ink-2" autoComplete="off" />
          {voice.supported && profile && (
            <IconButton type="button" label={voice.listening ? "Stop listening" : "Speak to Genie"} aria-pressed={voice.listening}
                        variant={voice.listening ? "primary" : "ghost"} disabled={busy}
                        className={cn(voice.listening && "motion-safe:animate-pulse")}
                        onClick={() => (voice.listening ? voice.stop() : voice.start())}>
              {voice.listening ? <Square /> : <Mic />}
            </IconButton>
          )}
          <IconButton type="submit" label="Send" variant="primary" disabled={busy || !input.trim() || !profile}>
            {busy && last?.role === "genie" ? <Spinner className="size-5" /> : <ArrowUp />}
          </IconButton>
        </div>
      </form>
    </section>
  )
}

/** Genie's mark: a small accent orb with a spark, the same at every size. */
function GenieMark({ size = "md" }: { size?: "sm" | "md" | "lg" }) {
  const box = { sm: "size-7 [&_svg]:size-3.5", md: "size-10 [&_svg]:size-5", lg: "size-14 [&_svg]:size-7" }[size]
  return (
    <span aria-hidden className={cn("grid shrink-0 place-items-center rounded-full bg-[radial-gradient(circle_at_30%_25%,#F0763E,#C4420E_70%)] text-white shadow-(--shadow-button)", box)}>
      <Sparkles />
    </span>
  )
}

/** Three dots while Genie is working; a real status line for screen readers. */
function Typing() {
  return (
    <p className="flex w-fit items-center gap-1 rounded-[20px] rounded-tl-[6px] bg-surface px-4 py-3.5" role="status">
      <span className="sr-only">Genie is thinking</span>
      {[0, 160, 320].map((d) => (
        <span key={d} aria-hidden className="size-1.5 animate-pulse rounded-full bg-ink-2" style={{ animationDelay: `${d}ms` }} />
      ))}
    </p>
  )
}

/**
 * The confirmation card: the bill Genie prepared, held by the server under a confirmation id. Nothing is ordered
 * until the user presses Confirm (or types yes); a high value order says why it will be asked about once more.
 */
function ConfirmCard({ preview, order, canConfirm, onConfirm }: {
  preview: GeniePreview; order?: Order; canConfirm: boolean; onConfirm: () => void
}) {
  return (
    <div data-slot="confirm-card" className="overflow-hidden rounded-[24px] bg-white shadow-(--shadow-float) ring-1 ring-black/5">
      <div className="flex items-center gap-3 px-fib2 pt-fib2">
        <span className="grid size-10 shrink-0 place-items-center rounded-[12px] bg-surface" aria-hidden><Receipt className="size-5" /></span>
        <div className="min-w-0 flex-1">
          <p className="type-eyebrow text-ink-2">Confirm your order</p>
          <p className="truncate type-headline">{preview.restaurant_name}</p>
        </div>
      </div>
      <BillTable bill={preview.bill} items={preview.items} compact className="mx-fib2 mt-fib2" />
      <div className="space-y-2 px-fib2 pb-fib2 pt-1">
        {preview.needs_ack && (
          <p className="rounded-[12px] bg-warning-tint px-3 py-2 type-caption text-ink">
            Genie will ask once more before placing this: {inr(preview.reasons.join("; "))}.
          </p>
        )}
        {canConfirm && (
          <>
            <Button size="lg" block className="bg-ink shadow-none hover:bg-black" onClick={onConfirm}>
              <ShieldCheck aria-hidden />Confirm and place · {rupees(preview.bill.total)}
            </Button>
            <p className="text-center type-caption text-ink-2">Pay on delivery. Nothing is ordered until you confirm.</p>
          </>
        )}
        {order && <p className="flex items-center justify-center gap-1.5 type-caption font-semibold text-veg"><CheckCircle2 className="size-4" aria-hidden />Confirmed</p>}
      </div>
    </div>
  )
}

const TOOL_ICON: Record<string, React.ComponentType<{ className?: string }>> = {
  search_restaurants: Search, get_menu: BookOpen, add_to_cart: ShoppingBag, update_cart_item: ShoppingBag,
  view_cart: ShoppingBag, preview_order: Receipt, place_order: Package, track_order: Bike, cancel_order: Ban,
  suggest_swap: Shuffle,
}

/** Every MCP tool call Genie made this turn, folded into one line; open it to see each step and any guardrail. */
function TraceList({ trace }: { trace: Trace[] }) {
  const [open, setOpen] = useState(false)
  const blocked = trace.filter((t) => t.blocked).length
  const running = trace.some((t) => t.ok === undefined)
  return (
    <div className="rounded-[16px] bg-white ring-1 ring-hairline">
      <button type="button" className="flex min-h-10 w-full items-center gap-2 rounded-[16px] px-3 py-2 text-left type-caption text-ink-2 hover:bg-surface"
              onClick={() => setOpen(!open)} aria-expanded={open}>
        <Wrench className="size-3.5 shrink-0" aria-hidden />
        <span className="min-w-0 flex-1">
          <span className="font-semibold text-ink">{trace.length} tool call{trace.length > 1 ? "s" : ""}</span>
          {running ? " · working" : null}
          {blocked ? <span className="font-semibold text-blocked"> · {blocked} blocked by a guardrail</span> : null}
        </span>
        <ChevronDown className={cn("size-4 shrink-0 transition-transform duration-(--duration-fast)", open && "rotate-180")} aria-hidden />
      </button>
      {!open && (
        <ul className="flex flex-wrap gap-1.5 px-3 pb-2.5" aria-label="Tools used">
          {trace.map((t, i) => {
            const Icon = TOOL_ICON[t.name] ?? Wrench
            const state = t.ok === undefined ? "running" : t.blocked ? "blocked" : t.ok ? "ok" : "failed"
            return (
              <li key={i} className={cn("inline-flex h-7 items-center gap-1 rounded-full px-2.5 type-caption font-medium",
                                        state === "blocked" ? "bg-blocked-tint text-blocked" : state === "failed" ? "bg-warning-tint text-ink" : "bg-surface text-ink",
                                        state === "running" && "animate-pulse")}>
                <Icon className="size-3.5" aria-hidden />{TOOL_LABEL[t.name] ?? t.name}
                {state !== "ok" && <span className="sr-only"> ({state})</span>}
              </li>
            )
          })}
        </ul>
      )}
      {open && (
        <ol className="relative mx-3 mb-2 space-y-2 border-t border-hairline pt-2">
          {trace.map((t, i) => {
            const Icon = TOOL_ICON[t.name] ?? Wrench
            const state = t.ok === undefined ? "running" : t.blocked ? "blocked" : t.ok ? "ok" : "failed"
            return (
              <li key={i} className="flex gap-2 type-caption">
                <span className={cn("grid size-6 shrink-0 place-items-center rounded-full",
                                    state === "ok" && "bg-veg-tint text-veg", state === "blocked" && "bg-blocked-tint text-blocked",
                                    state === "failed" && "bg-warning-tint text-warning", state === "running" && "bg-surface text-ink-2")} aria-hidden>
                  <Icon className="size-3.5" />
                </span>
                <span className="min-w-0 pt-0.5">
                  <strong className="font-semibold text-ink">{TOOL_LABEL[t.name] ?? t.name}</strong>
                  <span className="sr-only"> ({state === "ok" ? "done" : state})</span>
                  {t.summary ? <span className="text-ink-2"> · {inr(t.summary)}</span> : null}
                  {t.blocked && t.reason ? <span className="block text-blocked">{inr(t.reason)}</span> : null}
                </span>
              </li>
            )
          })}
        </ol>
      )}
    </div>
  )
}

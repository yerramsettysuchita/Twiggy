"use client"
/**
 * /group/<code>: the group order room (Phase 4.5 Batch C). Every rule lives in backend/app/services/groups.py; this
 * page only shows the room and sends taps.
 *   - Opening the link: a preview (restaurant, host's first name, people) and the join form (name, diet, allergies;
 *     no account). The member key comes back once and stays in this browser (localStorage, per room).
 *   - Host (signed in): share link and QR, budget and UPI id, flagged dishes to confirm, "Suggest a combo", and
 *     "Check out", which turns the room into the host's cart and opens the usual bill preview and confirmation.
 *   - Live: an EventSource on /events sends only the room version; on a newer version the page reads the state again
 *     with its own login or key. If the stream fails three times in a row the page polls every 4 s instead; it also
 *     reads again when the tab comes back into view or the network returns (resync).
 */
import { useCallback, useEffect, useRef, useState } from "react"
import Link from "next/link"
import QRCode from "qrcode"
import { Check, Copy, Flag, Plus, Share2, Sparkles, Trash2, Users, Wallet, Wifi, WifiOff } from "lucide-react"
import { Button } from "@/components/ds/button"
import { Card } from "@/components/ds/card"
import { Field, FormNote, TextInput } from "@/components/ds/field"
import { VegMark } from "@/components/ds/food"
import { Skeleton } from "@/components/ds/skeleton"
import { ALLERGENS, API_URL, DIETS, getToken } from "@/lib/api/client"
import { useCart } from "@/lib/cart"
import { useSession } from "@/lib/session"
import { cn, PAGE, rupees } from "@/lib/utils"
import { allergenLabel } from "./food-bits"

type Member = { id: number; name: string; diet: string; allergens: string[]; is_host: boolean }
type Item = { id: number; dish_id: string; name: string; quantity: number; line_total: number; member_id: number; member: string
  flagged: boolean; flag_reason: string | null; flagged_by: string | null; mine: boolean }
type Split = { member_id: number; name: string; is_host: boolean; food: number; fees_share: number; amount: number; upi_link: string | null }
type Room = { code: string; title: string; version: number; status: string; expires_at: string; restaurant_id: string
  restaurant_name: string; budget: number | null; upi_id: string | null; has_upi: boolean; order_id: string | null
  me: { member_id: number; name: string; is_host: boolean }; members: Member[]; max_people: number; items: Item[]
  flagged_count: number; total: number; over_budget_by: number; split: Split[]; split_rule: string
  bill: { subtotal: number; delivery_fee: number; total: number } | null }
type MenuDish = { dish_id: string; name: string; price: number; veg_type: string; rating: number }
type Preview = { title: string; restaurant_name: string; host: string; people: number; max_people: number; status: string }

const keyName = (code: string) => `twiggy.group.${code}`

/** fetch with the login (if any) and this room's member key (if any): the server decides who is looking */
async function call<T>(code: string, path: string, init: RequestInit = {}): Promise<{ data?: T; error?: { code: string; message: string } }> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set("Authorization", `Bearer ${token}`)
  const key = typeof window !== "undefined" ? localStorage.getItem(keyName(code)) : null
  if (key) headers.set("X-Group-Key", key)
  if (init.body) headers.set("Content-Type", "application/json")
  try {
    const r = await fetch(`${API_URL}/api/groups/${code}${path}`, { ...init, headers })
    const body = await r.json().catch(() => ({}))
    return r.ok ? { data: body as T } : { error: body?.error ?? { code: String(r.status), message: "Something went wrong. Try again." } }
  } catch {
    return { error: { code: "OFFLINE", message: "You seem to be offline. The room will catch up when you are back." } }
  }
}

export function GroupRoom({ code }: { code: string }) {
  const [room, setRoom] = useState<Room | null>(null)
  const [preview, setPreview] = useState<Preview | null>(null)
  const [needsJoin, setNeedsJoin] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [live, setLive] = useState<"stream" | "polling" | "connecting">("connecting")
  const version = useRef(0)

  const load = useCallback(async () => {
    const { data, error } = await call<Room>(code, "")
    if (data) {
      version.current = data.version
      setRoom(data)
      setNeedsJoin(false)
    } else if (error?.code === "NOT_IN_ROOM" || error?.code === "MISSING_TOKEN") {  // not in the room yet: offer to join
      setNeedsJoin(true)
    } else if (error && error.code !== "OFFLINE") {
      setError(error.message)
    }
  }, [code])

  useEffect(() => {
    void (async () => {
      const r = await fetch(`${API_URL}/api/groups/${code}/preview`).then((x) => (x.ok ? x.json() : null)).catch(() => null)
      if (!r) return setError("This group order does not exist. Check the link with the host.")
      setPreview(r)
      await load()
    })()
  }, [code, load])

  // live: version events, polling after repeated failures, resync on focus and when the network returns
  useEffect(() => {
    if (!room) return
    let es: EventSource | null = null
    let poll: ReturnType<typeof setInterval> | null = null
    let fails = 0
    const startPolling = () => {
      es?.close()
      setLive("polling")
      if (!poll) poll = setInterval(() => void load(), 4000)
    }
    try {
      es = new EventSource(`${API_URL}/api/groups/${code}/events`)
      es.addEventListener("version", (e) => {
        fails = 0
        setLive("stream")
        const v = JSON.parse((e as MessageEvent).data).version as number
        if (v > version.current) void load()
      })
      es.onerror = () => { if (++fails >= 3) startPolling() }  // the browser reconnects by itself until then
    } catch { startPolling() }
    const resync = () => { if (document.visibilityState === "visible") void load() }
    window.addEventListener("online", resync)
    document.addEventListener("visibilitychange", resync)
    const safety = setInterval(() => void load(), 30_000)  // a slow net never leaves the page far behind
    return () => {
      es?.close()
      if (poll) clearInterval(poll)
      clearInterval(safety)
      window.removeEventListener("online", resync)
      document.removeEventListener("visibilitychange", resync)
    }
  }, [room?.code, code, load]) // eslint-disable-line react-hooks/exhaustive-deps

  if (error && !room) return <div className={cn(PAGE, "py-fib4")}><FormNote tone="error">{error}</FormNote></div>
  if (needsJoin && preview) return <JoinForm code={code} preview={preview} onJoined={load} />
  if (!room) return <div className={cn(PAGE, "space-y-fib2 py-fib4")} aria-busy="true"><Skeleton className="h-28 w-full rounded-card" /><Skeleton className="h-64 w-full rounded-card" /></div>
  return <RoomView room={room} reload={load} live={live} />
}

// ---------------------------------------------------------------- join

function JoinForm({ code, preview, onJoined }: { code: string; preview: Preview; onJoined: () => Promise<void> }) {
  const { profile } = useSession()
  const [name, setName] = useState(profile?.name ?? "")
  const [diet, setDiet] = useState<string>(profile?.diet ?? "veg")
  const [allergens, setAllergens] = useState<string[]>(profile?.allergens ?? [])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const closed = preview.status !== "open"

  async function join(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true); setError(null)
    const r = await fetch(`${API_URL}/api/groups/${code}/join`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, diet, allergens }) })
    const body = await r.json().catch(() => ({}))
    setBusy(false)
    if (!r.ok) return setError(body?.error?.message ?? "Could not join. Try again.")
    localStorage.setItem(keyName(code), body.member_key)
    await onJoined()
  }

  return (
    <div className={cn(PAGE, "max-w-xl py-fib4")}>
      <p className="type-caption font-semibold uppercase tracking-[0.06em] text-accent-700">Group order</p>
      <h1 className="mt-1 type-title">{preview.title}</h1>
      <p className="mt-1 type-subhead text-ink-2">{preview.host} invited you to order together from {preview.restaurant_name}. {preview.people} of {preview.max_people} people are in.</p>
      {closed ? (
        <FormNote tone="note" className="mt-fib3">{preview.status === "ordered" ? "The host already placed this order." : "This group order has ended."}</FormNote>
      ) : (
        <form onSubmit={join} className="mt-fib3 space-y-fib3 rounded-card bg-white p-fib3 shadow-(--shadow-card)">
          <Field id="g-name" label="Your name">
            <TextInput id="g-name" value={name} maxLength={40} onChange={(e) => setName(e.target.value)} autoComplete="given-name" />
          </Field>
          <fieldset className="space-y-2">
            <legend className="type-subhead font-semibold">Your diet</legend>
            <div className="flex flex-wrap gap-2">
              {DIETS.map((d) => (
                <label key={d.value} className={cn("inline-flex h-11 cursor-pointer items-center gap-2 rounded-full px-4 text-sm font-medium ring-1",
                  diet === d.value ? "bg-ink text-white ring-ink" : "bg-white ring-hairline")}>
                  <input type="radio" name="g-diet" value={d.value} checked={diet === d.value} onChange={() => setDiet(d.value)} className="sr-only" />
                  {d.label}
                </label>
              ))}
            </div>
          </fieldset>
          <fieldset className="space-y-2">
            <legend className="type-subhead font-semibold">Allergies</legend>
            <div className="flex flex-wrap gap-2">
              {ALLERGENS.map((a) => {
                const on = allergens.includes(a.value)
                return (
                  <label key={a.value} className={cn("inline-flex h-11 cursor-pointer items-center gap-1.5 rounded-full px-4 text-sm font-medium ring-1",
                    on ? "bg-blocked-tint text-blocked ring-blocked/40" : "bg-white ring-hairline")}>
                    <input type="checkbox" checked={on} className="sr-only"
                           onChange={() => setAllergens(on ? allergens.filter((x) => x !== a.value) : [...allergens, a.value])} />
                    {on && <Check className="size-4" aria-hidden />}{a.label}
                  </label>
                )
              })}
            </div>
          </fieldset>
          <p className="type-caption text-ink-2">Your name, diet and allergies are shown to everyone in this room, so the menu stays safe for all of you. No account needed.</p>
          {error && <FormNote tone="error">{error}</FormNote>}
          <Button type="submit" size="lg" block loading={busy} disabled={!name.trim()}>Join the group order</Button>
        </form>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- the room

function RoomView({ room, reload, live }: { room: Room; reload: () => Promise<void>; live: string }) {
  const [menu, setMenu] = useState<{ dishes: MenuDish[]; note: string } | null>(null)
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const host = room.me.is_host
  const open = room.status === "open"
  const people = room.members.map((m) => `${m.id}:${m.diet}:${m.allergens.join(",")}`).join("|")

  useEffect(() => {
    void call<{ dishes: MenuDish[]; note: string }>(room.code, "/menu").then(({ data }) => setMenu(data ?? null))
  }, [room.code, people])  // the safe menu changes only when someone joins or leaves

  async function act(path: string, init: RequestInit, done?: string) {
    setBusy(true); setNote(null)
    const { error } = await call(room.code, path, init)
    setBusy(false)
    if (error) setNote({ ok: false, text: error.message })
    else if (done) setNote({ ok: true, text: done })
    await reload()
  }

  return (
    <div className={cn(PAGE, "space-y-fib3 py-fib3 lg:py-fib4")}>
      <header className="space-y-1">
        <p className="flex items-center gap-2 type-caption font-semibold uppercase tracking-[0.06em] text-accent-700">
          <Users className="size-4" aria-hidden />Group order · {room.members.length} of {room.max_people}
          <span className="ml-auto inline-flex items-center gap-1 normal-case tracking-normal text-ink-2" role="status">
            {live === "polling" ? <WifiOff className="size-3.5" aria-hidden /> : <Wifi className="size-3.5" aria-hidden />}
            {live === "stream" ? "Live" : live === "polling" ? "Updating every few seconds" : "Connecting"}
          </span>
        </p>
        <h1 className="type-title">{room.title}</h1>
        <p className="type-subhead text-ink-2">
          From <Link href={`/restaurants/${room.restaurant_id}`} className="font-semibold text-ink hover:underline">{room.restaurant_name}</Link>
          {" · "}{room.status === "expired" ? "ended" : `open until ${new Date(room.expires_at).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}`}
        </p>
      </header>

      {room.status === "ordered" && (
        <FormNote tone="ok">The host placed this order{room.order_id ? ` (${room.order_id})` : ""} and pays Twiggy for it.
          {host && room.order_id && <> <Link href={`/orders/${room.order_id}`} className="font-semibold underline">Track it</Link></>}</FormNote>
      )}
      {room.status === "checkout" && (
        <FormNote tone="note">{host ? "The room is in your cart. Review the bill there and confirm to place it." : "The host is checking out. Changes are paused."}</FormNote>
      )}
      {note && <FormNote tone={note.ok ? "ok" : "error"}>{note.text}</FormNote>}

      <div className="grid gap-fib3 lg:grid-cols-[1.618fr_1fr]">
        <div className="space-y-fib3">
          {host && open && <ShareCard code={room.code} />}
          <People room={room} busy={busy} onRemove={(m) => act(`/members/${m.id}`, { method: "DELETE" }, `${m.name} was removed.`)} />
          <Picks room={room} busy={busy} onRemove={(it) => act(`/items/${it.id}`, { method: "DELETE" },
            it.flagged ? `Removed ${it.name}. Thanks for confirming.` : `Removed ${it.name}.`)} />
          {open && (
            <Card inset>
              <section aria-labelledby="g-menu" className="space-y-fib2">
                <h2 id="g-menu" className="type-headline">Safe for everyone</h2>
                {menu ? <p className="-mt-fib1 type-caption text-ink-2">{menu.note}</p> : <Skeleton className="h-40 w-full" />}
                <ul className="divide-y divide-hairline">
                  {menu?.dishes.slice(0, 25).map((d) => (
                    <li key={d.dish_id} className="flex items-center gap-3 py-2">
                      <VegMark type={d.veg_type} />
                      <span className="min-w-0 flex-1 type-subhead">{d.name}<span className="num block type-caption text-ink-2">{rupees(d.price)} · ★ {d.rating.toFixed(1)}</span></span>
                      <Button variant="secondary" size="sm" disabled={busy}
                              onClick={() => act("/items", { method: "POST", body: JSON.stringify({ dish_id: d.dish_id, quantity: 1 }) }, `Added ${d.name}.`)}>
                        <Plus aria-hidden />Add<span className="sr-only"> {d.name}</span>
                      </Button>
                    </li>
                  ))}
                </ul>
              </section>
            </Card>
          )}
        </div>
        <div className="space-y-fib3 lg:sticky lg:top-[calc(var(--header-h)+21px)] lg:self-start">
          <Totals room={room} />
          {host && <HostActions room={room} busy={busy} act={act} reload={reload} />}
        </div>
      </div>
    </div>
  )
}

function ShareCard({ code }: { code: string }) {
  const [svg, setSvg] = useState("")
  const [copied, setCopied] = useState(false)
  // Rendered only after the room state has loaded in the browser, so window is always there.
  const link = typeof window === "undefined" ? "" : `${window.location.origin}/group/${code}`
  useEffect(() => {
    void QRCode.toString(link, { type: "svg", margin: 0, errorCorrectionLevel: "M", color: { dark: "#2B2118", light: "#FFFFFF" } }).then(setSvg)
  }, [link])
  async function share() {
    if (navigator.share) await navigator.share({ title: "Join my Twiggy group order", url: link }).catch(() => {})
    else { await navigator.clipboard?.writeText(link).catch(() => {}); setCopied(true) }
  }
  return (
    <Card inset>
      <section aria-labelledby="g-share" className="flex flex-wrap items-center gap-fib3">
        <div className="size-28 shrink-0 rounded-[12px] bg-white p-2 ring-1 ring-hairline [&_svg]:size-full" role="img"
             aria-label="QR code for the room link" dangerouslySetInnerHTML={{ __html: svg }} />
        <div className="min-w-0 flex-1 space-y-2">
          <h2 id="g-share" className="type-headline">Invite your group</h2>
          <p className="break-all type-caption text-ink-2" data-testid="room-link">{link}</p>
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" onClick={() => void share()}><Share2 aria-hidden />Share link</Button>
            <Button variant="tertiary" size="sm" onClick={() => { void navigator.clipboard?.writeText(link).then(() => setCopied(true)) }}>
              <Copy aria-hidden />{copied ? "Copied" : "Copy"}
            </Button>
          </div>
          <p className="type-caption text-ink-2">Up to 8 people. The link stops working after 2 hours.</p>
        </div>
      </section>
    </Card>
  )
}

function People({ room, busy, onRemove }: { room: Room; busy: boolean; onRemove: (m: Member) => void }) {
  return (
    <Card inset>
      <section aria-labelledby="g-people" className="space-y-fib2">
        <h2 id="g-people" className="type-headline">Who is in</h2>
        <ul className="flex flex-wrap gap-2">
          {room.members.map((m) => (
            <li key={m.id} className="inline-flex min-h-11 items-center gap-2 rounded-full bg-surface py-1 pl-3 pr-1 type-subhead">
              <span className="font-semibold">{m.name}{m.is_host ? " (host)" : ""}{m.id === room.me.member_id ? " · you" : ""}</span>
              <span className="type-caption text-ink-2">{DIETS.find((d) => d.value === m.diet)?.label}{m.allergens.length ? ` · no ${m.allergens.map(allergenLabel).join(", ").toLowerCase()}` : ""}</span>
              {room.me.is_host && !m.is_host && room.status === "open" ? (
                <button type="button" disabled={busy} onClick={() => onRemove(m)} aria-label={`Remove ${m.name} from the room`}
                        className="grid size-9 place-items-center rounded-full text-ink-2 hover:bg-white hover:text-blocked"><Trash2 className="size-4" aria-hidden /></button>
              ) : <span className="w-2" />}
            </li>
          ))}
        </ul>
      </section>
    </Card>
  )
}

function Picks({ room, busy, onRemove }: { room: Room; busy: boolean; onRemove: (it: Item) => void }) {
  return (
    <Card inset>
      <section aria-labelledby="g-picks" className="space-y-fib2">
        <h2 id="g-picks" className="type-headline">Picked so far</h2>
        {room.flagged_count > 0 && (
          <FormNote tone="error">{room.flagged_count} dish{room.flagged_count === 1 ? " is" : "es are"} not safe for someone who joined later.
            {room.me.is_host ? " Remove each one to confirm. Checkout waits until then." : " The host will confirm the removal."}</FormNote>
        )}
        {room.items.length === 0 ? <p className="type-subhead text-ink-2">Nothing yet. Add something from the safe menu.</p> : (
          <ul className="divide-y divide-hairline">
            {room.items.map((it) => (
              <li key={it.id} className={cn("flex items-start gap-3 py-2", it.flagged && "rounded-[12px] bg-blocked-tint px-2")}>
                <div className="min-w-0 flex-1">
                  <p className="type-subhead"><span className="font-semibold">{it.quantity} × {it.name}</span> <span className="text-ink-2">· {it.member}</span></p>
                  {it.flagged && <p className="flex items-start gap-1 type-caption text-blocked"><Flag className="mt-0.5 size-3.5 shrink-0" aria-hidden />Flagged for {it.flagged_by}: {it.flag_reason}</p>}
                </div>
                <span className="num type-subhead">{rupees(it.line_total)}</span>
                {room.status === "open" && (room.me.is_host || it.mine) && (
                  <Button variant={it.flagged ? "primary" : "tertiary"} size="sm" disabled={busy} onClick={() => onRemove(it)}>
                    {it.flagged ? "Remove" : <Trash2 aria-hidden />}<span className="sr-only">{it.flagged ? ` ${it.name}, confirm` : ` Remove ${it.name}`}</span>
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </Card>
  )
}

function Totals({ room }: { room: Room }) {
  const pct = room.budget ? Math.min(100, Math.round((room.total / room.budget) * 100)) : 0
  const mine = room.split.find((s) => s.member_id === room.me.member_id)
  return (
    <Card inset>
      <section aria-labelledby="g-total" className="space-y-fib2">
        <h2 id="g-total" className="flex items-baseline justify-between type-headline">Total<span className="num text-[1.375rem] font-bold" aria-live="polite">{rupees(room.total)}</span></h2>
        {room.bill && <p className="num -mt-1 type-caption text-ink-2">Food {rupees(room.bill.subtotal)} + one delivery fee + GST. Nothing else.</p>}
        {room.budget ? (
          <div className="space-y-1">
            <div className="h-2 overflow-hidden rounded-full bg-surface-2" role="progressbar" aria-valuenow={room.total} aria-valuemin={0} aria-valuemax={room.budget} aria-label="Group budget used">
              <div className={cn("h-full rounded-full", room.over_budget_by ? "bg-blocked" : "bg-veg")} style={{ width: `${pct}%` }} />
            </div>
            <p className={cn("num type-caption", room.over_budget_by ? "font-semibold text-blocked" : "text-ink-2")}>
              {room.over_budget_by ? `Rs ${room.over_budget_by} over the group budget of ${rupees(room.budget)}` : `Group budget ${rupees(room.budget)}`}
            </p>
          </div>
        ) : null}
        <ul className="space-y-1">
          {room.split.map((s) => (
            <li key={s.member_id} className="flex items-center justify-between gap-2 type-subhead">
              <span>{s.name}{s.is_host ? " (host)" : ""}</span><span className="num font-semibold">{rupees(s.amount)}</span>
            </li>
          ))}
        </ul>
        <p className="type-caption text-ink-2">{room.split_rule}</p>
        {mine?.upi_link && room.status !== "expired" && (
          <a href={mine.upi_link} className="inline-flex h-11 items-center gap-2 rounded-full bg-ink px-4 text-sm font-semibold text-white">
            <Wallet className="size-4" aria-hidden />Pay the host {rupees(mine.amount)} by UPI
          </a>
        )}
        {mine?.upi_link && <p className="type-caption text-ink-2">Opens your UPI app with the host&rsquo;s UPI id. The money goes to the host, not to Twiggy.</p>}
      </section>
    </Card>
  )
}

function HostActions({ room, busy, act, reload }: { room: Room; busy: boolean; act: (p: string, i: RequestInit, d?: string) => Promise<void>; reload: () => Promise<void> }) {
  const { refresh, setOpen } = useCart()
  const [budget, setBudget] = useState(room.budget ? String(room.budget) : "")
  const [upi, setUpi] = useState(room.upi_id ?? "")
  const [error, setError] = useState<string | null>(null)

  // the cart sheet announces a placed order: link it to this room so every member sees it
  useEffect(() => {
    if (room.status !== "checkout") return
    const onPlaced = (e: Event) => {
      const id = (e as CustomEvent<{ order_id: string }>).detail.order_id
      void call(room.code, "/placed", { method: "POST", body: JSON.stringify({ order_id: id }) }).then(() => reload())
    }
    window.addEventListener("twiggy:order-placed", onPlaced)
    return () => window.removeEventListener("twiggy:order-placed", onPlaced)
  }, [room.status, room.code, reload])

  async function checkout() {
    setError(null)
    const { error } = await call(room.code, "/checkout", { method: "POST" })
    if (error) return setError(error.message)
    await refresh()
    setOpen(true)  // the usual bill preview and the host's yes (confirmation id) happen in the cart sheet
    await reload()
  }

  if (room.status === "ordered" || room.status === "expired") return null
  return (
    <Card inset>
      <section aria-labelledby="g-host" className="space-y-fib2">
        <h2 id="g-host" className="type-headline">Host</h2>
        {room.status === "checkout" ? (
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => { void refresh(); setOpen(true) }}>Open the bill</Button>
            <Button variant="tertiary" disabled={busy} onClick={() => act("", { method: "PATCH", body: JSON.stringify({ budget: room.budget, upi_id: room.upi_id, reopen: true }) }, "The room is open again.")}>Reopen the room</Button>
          </div>
        ) : (
          <>
            <form className="grid gap-2 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); void act("", { method: "PATCH", body: JSON.stringify({ budget: budget ? Number(budget) : null, upi_id: upi.trim() || null }) }, "Saved.") }}>
              <Field id="g-budget" label="Group budget (₹, final total)">
                <TextInput id="g-budget" inputMode="numeric" value={budget} onChange={(e) => setBudget(e.target.value.replace(/\D/g, ""))} placeholder="Optional" />
              </Field>
              <Field id="g-upi" label="Your UPI id, for split requests">
                <TextInput id="g-upi" value={upi} onChange={(e) => setUpi(e.target.value)} placeholder="name@bank (optional)" autoComplete="off" />
              </Field>
              <Button type="submit" variant="secondary" size="sm" className="w-fit" disabled={busy}>Save</Button>
            </form>
            <Button variant="secondary" block disabled={busy} onClick={() => act("/combo", { method: "POST" }, "Added a safe pick for everyone who had not chosen.")}>
              <Sparkles aria-hidden />Suggest a combo
            </Button>
            <p className="-mt-1 type-caption text-ink-2">For each person who has not picked: the best rated dish safe for everyone, within an even share of the budget.</p>
            {error && <FormNote tone="error">{error}</FormNote>}
            <Button size="lg" block disabled={busy || room.items.length === 0 || room.flagged_count > 0} onClick={() => void checkout()}>
              Check out · {rupees(room.total)}
            </Button>
            <p className="type-caption text-ink-2">You pay Twiggy for the whole order. Next: the bill preview, then your yes. Nothing is placed before that.</p>
          </>
        )}
      </section>
    </Card>
  )
}

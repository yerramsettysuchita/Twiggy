"use client"
/**
 * Order replay: the story of one order, rebuilt by the server from the audit log (GET /api/orders/{id}/replay,
 * services/orders.py replay): what was searched, what was blocked and why, the preview with its confirmation id,
 * the user's yes, and what happened after. "Play" reveals the steps one by one (instant with reduced motion).
 * The link to it works only for the signed-in owner: the API checks ownership, so sharing stays inside the account.
 * Owner audit P0.7: plain words only (the activity log's names, never a raw event name), account steps such as
 * signing up or saving an address left out, and a run of "ignored hidden instructions" shown once with a count.
 */
import { useEffect, useRef, useState } from "react"
import { Check, Link2, Play, ShieldX } from "lucide-react"
import { Button } from "@/components/ds/button"
import { Card } from "@/components/ds/card"
import { api, type Schemas } from "@/lib/api/client"
import { cn, inr } from "@/lib/utils"
import { plain, reasonText } from "./activity-log"

type Replay = Schemas["ReplayOut"]
const WHO: Record<string, string> = { web: "You", genie: "Genie", mcp: "MCP client", system: "Twiggy" }
/** Account housekeeping that happens to fall in the window before an order: not part of the order's story. */
const ACCOUNT = new Set(["verify_email", "signup", "login", "address_saved", "address_updated", "address_deleted",
  "address_default", "set_phone", "verify_phone", "push_prompt", "eval_token", "update_profile"])
type Step = Replay["steps"][number]
/** The server's step name when it is already words (e.g. a search with its query), else the activity log's name. */
const words = (s: Step) => (/^[a-z_]+$/.test(s.step) ? plain(s.tool) : s.step)
/** Read-only look-ups (cart, tracking) say nothing about how the order was decided: left out of the story. */
const LOOKS = new Set(["view_cart", "track_order"])
type Row = { s: Step; count: number; shielded: number }
/** One row per decision: each shield row is folded into the search that triggered it (it follows that search),
 *  and identical rows in a row (same words, actor, outcome, no confirmation id) become one row "(N times)". */
function story(steps: Step[]): Row[] {
  const out: Row[] = []
  for (const s of steps) {
    if (ACCOUNT.has(s.tool) || LOOKS.has(s.tool)) continue
    const last = out.at(-1)
    if (last && s.tool === "injection_shield" && last.s.tool !== "injection_shield") { last.shielded++; continue }
    if (last && !s.confirmation_id && !last.s.confirmation_id && words(s) === words(last.s)
        && s.actor === last.s.actor && s.outcome === last.s.outcome) { last.count++; continue }
    out.push({ s, count: 1, shielded: 0 })
  }
  return out
}

export function OrderReplay({ orderId }: { orderId: string }) {
  const [data, setData] = useState<Replay | null>(null)
  const [shown, setShown] = useState<number>(Infinity)
  const [copied, setCopied] = useState(false)
  const timer = useRef<ReturnType<typeof setInterval> | null>(null)

  useEffect(() => {
    void api.GET("/api/orders/{order_id}/replay", { params: { path: { order_id: orderId } } }).then(({ data }) => setData(data ?? null))
    return () => { if (timer.current) clearInterval(timer.current) }
  }, [orderId])

  const steps = story(data?.steps ?? [])
  if (!steps.length) return null

  function play() {
    if (timer.current) clearInterval(timer.current)
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return setShown(Infinity)
    setShown(0)
    timer.current = setInterval(() => setShown((n) => {
      if (n + 1 >= steps.length && timer.current) clearInterval(timer.current)
      return n + 1
    }), 700)
  }
  async function copy() {
    await navigator.clipboard?.writeText(`${window.location.origin}/orders/${orderId}#replay`).catch(() => {})
    setCopied(true)
  }

  return (
    <Card inset>
    <section id="replay" aria-labelledby="replay-h" className="space-y-fib2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="replay-h" className="type-headline">How this order happened</h2>
        <div className="flex gap-1">
          <Button variant="tertiary" size="sm" onClick={play}><Play aria-hidden />Replay</Button>
          <Button variant="tertiary" size="sm" onClick={() => void copy()}><Link2 aria-hidden />{copied ? "Link copied" : "Copy link"}</Button>
        </div>
      </div>
      <p className="-mt-fib1 type-caption text-ink-2">From the activity log. The link opens only for you, signed in.</p>
      <ol aria-live="polite" className="space-y-2">
        {steps.map(({ s, count, shielded }, i) => {
          const blocked = s.outcome !== "ok"
          return (
            <li key={i} className={cn("flex gap-fib2 transition-[opacity,translate] duration-(--duration-base)", i > shown && "pointer-events-none translate-y-1 opacity-0")}
                aria-hidden={i > shown || undefined}>
              <span className={cn("mt-0.5 grid size-6 shrink-0 place-items-center rounded-full", blocked ? "bg-nonveg/10 text-nonveg" : "bg-ink text-white")} aria-hidden>
                {blocked ? <ShieldX className="size-3.5" /> : <Check className="size-3.5" />}
              </span>
              <div className="min-w-0 flex-1">
                <p className="type-subhead"><span className="font-semibold">{inr(words(s))}{count > 1 && <span className="num font-normal text-ink-2"> ({count} times)</span>}</span> <span className="text-ink-2">· {WHO[s.actor] ?? s.actor}</span></p>
                {blocked && s.blocked_reason && <p className="type-caption text-ink">{inr(reasonText(s.blocked_reason))}</p>}
                {shielded > 0 && (
                  <p className="flex items-center gap-1 type-caption text-ink-2">
                    <ShieldX className="size-3.5 shrink-0 text-nonveg" aria-hidden />
                    {shielded > 1 ? `Ignored instructions hidden in restaurant text (${shielded} times)` : "Ignored instructions hidden in a restaurant description"}
                  </p>
                )}
                {s.confirmation_id && <p className="num type-caption text-ink-2">Confirmation {s.confirmation_id}</p>}
                <time dateTime={s.at} className="num type-caption text-ink-2">{new Date(s.at).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</time>
              </div>
            </li>
          )
        })}
      </ol>
    </section>
    </Card>
  )
}

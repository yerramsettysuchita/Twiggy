"use client"
/**
 * After an order (owner audit P2.17 and P2.18).
 * RateOrder: food, packaging and rider, 1 to 5 each (packaging optional), and an optional comment; only after
 * delivery (the server refuses earlier). The ratings then show here and in the profile's order list.
 * ReorderButton: one tap refills the cart from this order. The server re-checks every dish against today's profile,
 * opening and delivery, and says what changed (prices, skipped dishes, the new total) before the user goes to the
 * cart; nothing is ordered until the cart's own "Place order" tap.
 */
import { useState } from "react"
import Link from "next/link"
import { RotateCcw, Star } from "lucide-react"
import { Button } from "@/components/ds/button"
import { Card } from "@/components/ds/card"
import { TextInput } from "@/components/ds/field"
import { api, errorOf, type Order, type Schemas } from "@/lib/api/client"
import { useCart } from "@/lib/cart"
import { cn, rupees } from "@/lib/utils"

type Rating = { food?: number | null; rider?: number | null; packaging?: number | null; comment?: string | null }
const ASPECTS = [["food", "Food"], ["packaging", "Packaging"], ["rider", "Rider"]] as const

function Stars({ label, value, onChange }: { label: string; value: number; onChange?: (v: number) => void }) {
  return (
    <div className="flex items-center gap-fib2" role={onChange ? "radiogroup" : undefined} aria-label={onChange ? label : undefined}>
      <span className="w-24 type-subhead">{label}</span>
      <span className="flex gap-0.5">
        {[1, 2, 3, 4, 5].map((n) => onChange ? (
          <button key={n} type="button" role="radio" aria-checked={value === n} aria-label={`${n} of 5`} onClick={() => onChange(n)}
                  className="grid size-10 place-items-center rounded-full focus-visible:outline-3 focus-visible:outline-accent-600">
            <Star className={cn("size-6", n <= value ? "fill-accent-600 text-accent-600" : "text-hairline")} aria-hidden />
          </button>
        ) : (
          <Star key={n} className={cn("size-4", n <= value ? "fill-accent-600 text-accent-600" : "text-hairline")} aria-hidden />
        ))}
      </span>
      {!onChange && <span className="sr-only">{value} of 5</span>}
    </div>
  )
}

export function RateOrder({ order, onRated }: { order: Order; onRated: (o: Order) => void }) {
  const given = (order.delivery?.rating ?? null) as Rating | null
  const [v, setV] = useState({ food: 0, packaging: 0, rider: 0 })
  const [comment, setComment] = useState("")
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  if (given?.food) {
    return (
      <Card inset>
        <section aria-labelledby="rated" className="space-y-2">
          <h2 id="rated" className="type-headline">Your rating</h2>
          {ASPECTS.map(([k, label]) => given[k] ? <Stars key={k} label={label} value={given[k] as number} /> : null)}
          {given.comment && <p className="type-subhead text-ink-2">&ldquo;{given.comment}&rdquo;</p>}
        </section>
      </Card>
    )
  }
  async function send() {
    setBusy(true)
    const { data, error: err } = await api.POST("/api/orders/{order_id}/rating", {
      params: { path: { order_id: order.order_id } },
      body: { food: v.food, rider: v.rider, packaging: v.packaging || null, comment: comment.trim() },
    })
    setBusy(false)
    if (data) onRated(data)
    else setError(errorOf(err).message)
  }
  return (
    <Card inset>
      <section aria-labelledby="rate" className="space-y-fib1">
        <h2 id="rate" className="type-headline">How was it?</h2>
        {ASPECTS.map(([k, label]) => <Stars key={k} label={label} value={v[k]} onChange={(n) => setV((s) => ({ ...s, [k]: n }))} />)}
        <label className="block type-caption text-ink-2">A word for the kitchen or rider (optional)
          <TextInput value={comment} maxLength={500} onChange={(e) => setComment(e.target.value)} className="mt-1 h-11 w-full" />
        </label>
        {error && <p role="alert" className="type-caption text-warning">{error}</p>}
        <Button size="sm" disabled={busy || !v.food || !v.rider} onClick={() => void send()}>Send rating</Button>
        {(!v.food || !v.rider) && <p className="type-caption text-ink-2">Food and rider are needed; packaging is optional.</p>}
      </section>
    </Card>
  )
}

type Reorder = Schemas["ReorderView"]
const SKIP_WORDS: Record<string, string> = {
  ALLERGEN_CONFLICT: "not safe for your allergies now", DIET_CONFLICT: "not safe for your diet now",
  RESTAURANT_CLOSED: "the restaurant is closed now", OUTSIDE_DELIVERY_AREA: "the restaurant does not deliver to you now",
  DISH_NOT_FOUND: "no longer on the menu",
}

export function ReorderButton({ orderId }: { orderId: string }) {
  const { cart, refresh } = useCart()
  const [asked, setAsked] = useState(false)
  const [busy, setBusy] = useState(false)
  const [res, setRes] = useState<Reorder | null>(null)
  const [error, setError] = useState("")
  const replaces = (cart?.items.length ?? 0) > 0
  async function go() {
    if (replaces && !asked) return setAsked(true)
    setBusy(true)
    const { data, error: err } = await api.POST("/api/orders/{order_id}/reorder", { params: { path: { order_id: orderId } } })
    setBusy(false)
    if (!data) return setError(errorOf(err).message)
    setRes(data)
    await refresh()
  }
  if (res) {
    const names = new Map(res.cart.items.map((i) => [i.dish_id, i.name]))
    return (
      <Card inset>
        <section aria-labelledby="reordered" className="space-y-2" role="status">
          <h2 id="reordered" className="type-headline">Your cart is refilled</h2>
          <p className="type-subhead">{res.added.length} of {res.added.length + res.skipped.length} dishes added, each checked against your passport again.</p>
          {(res.price_changes ?? []).map((c) => (
            <p key={c.dish_id} className="num type-subhead">{c.name}: was {rupees(c.was)}, now {rupees(c.now)}</p>
          ))}
          {res.skipped.map((s) => (
            <p key={String(s.dish_id)} className="type-subhead text-warning">Skipped {names.get(String(s.dish_id)) ?? String(s.dish_id)}: {SKIP_WORDS[String(s.code)] ?? String(s.reason)}</p>
          ))}
          {res.new_total != null && (
            <p className="num type-subhead">Total then {rupees(res.old_total)} · now {rupees(res.new_total)} (food, delivery and GST)</p>
          )}
          {res.added.length > 0
            ? <Link href="/cart" className="inline-flex h-11 items-center rounded-full bg-accent-600 px-fib3 type-subhead font-semibold text-white">Review the cart</Link>
            : <p className="type-subhead text-ink-2">Nothing from this order can be added today.</p>}
        </section>
      </Card>
    )
  }
  return (
    <div className="space-y-1">
      <Button variant="secondary" size="lg" block loading={busy} onClick={() => void go()}>
        <RotateCcw aria-hidden />{asked ? "Yes, replace my cart" : "Reorder"}
      </Button>
      {asked && <p className="type-caption text-ink-2">Your cart has other dishes; reordering replaces them.</p>}
      {error && <p role="alert" className="type-caption text-warning">{error}</p>}
    </div>
  )
}

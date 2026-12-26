"use client"
/**
 * D1 mood to meal (backend/app/services/mood.py): pick a mood, get 3 safe picks, each with its reasons, final total
 * (food + delivery + GST) and delivery time. A mood is a name for an existing discovery mode, so the picks are as safe
 * as any search: diet and allergens are checked in the commerce layer, and "Add" goes through the same cart checks.
 * Fewer than 3 picks are said honestly; nothing is relaxed to fill the row. When no restaurant keeps the mood's hours
 * (late night where nothing is open past midnight), the 3 safe places that open earliest are listed with their hours.
 */
import { useState } from "react"
import Link from "next/link"
import { Check, Plus } from "lucide-react"
import { Button } from "@/components/ds/button"
import { Chip } from "@/components/ds/chip"
import { VegMark } from "@/components/ds/food"
import { Skeleton } from "@/components/ds/skeleton"
import { api, errorOf, type Schemas } from "@/lib/api/client"
import { useCart } from "@/lib/cart"
import { rupees } from "@/lib/utils"

type Mood = Schemas["MoodOut"]
const MOODS = [
  { id: "comfort", label: "Comfort food" }, { id: "light", label: "Something light" },
  { id: "protein", label: "Protein, please" }, { id: "hurry", label: "In a hurry" },
  { id: "budget", label: "Easy on the wallet" }, { id: "late", label: "Late-night hunger" },
] as const

export function MoodMeal() {
  const { add } = useCart()
  const [chosen, setChosen] = useState<string | null>(null)
  const [out, setOut] = useState<Mood | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [added, setAdded] = useState<Record<string, string>>({})

  async function pick(id: string) {
    setChosen(id); setOut(null); setError(null); setAdded({})
    const { data, error } = await api.GET("/api/mood/{mood}", { params: { path: { mood: id } } })
    if (!data) return setError(errorOf(error).message)
    setOut(data)
  }

  async function addPick(dishId: string) {
    const r = await add(dishId)
    setAdded((a) => ({ ...a, [dishId]: r.error ?? "added" }))
  }

  return (
    <section aria-labelledby="mood-title" className="section-gap">
      <h2 id="mood-title" className="type-section">What are you in the mood for?</h2>
      <p className="mt-1 type-subhead text-ink-2">Three picks, each safe for you, with the full price and why it fits.</p>
      <div role="group" aria-label="Moods" className="mt-fib2 flex flex-wrap gap-2">
        {MOODS.map((m) => (
          <Chip key={m.id} selected={chosen === m.id} onClick={() => void pick(m.id)}>{m.label}</Chip>
        ))}
      </div>

      <div aria-live="polite" className="mt-fib3">
        {chosen && !out && !error && (
          <div className="grid gap-fib2 md:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-44 rounded-card" />)}</div>
        )}
        {error && <p role="alert" className="type-subhead text-blocked">{error}</p>}
        {out && (
          <>
            {out.picks.length > 0 && (
              <ul className="grid gap-fib2 md:grid-cols-3">
                {out.picks.map((p) => (
                  <li key={p.dish_id} className="flex flex-col rounded-card bg-white p-fib2 shadow-(--shadow-card)">
                    <div className="flex items-start gap-2">
                      <VegMark type={p.veg_type} className="mt-1" />
                      <div className="min-w-0 flex-1">
                        <p className="type-headline">{p.dish_name}</p>
                        <Link href={`/restaurants/${p.restaurant_id}`} className="type-subhead text-ink-2 underline-offset-2 hover:underline">
                          {p.restaurant_name} · {p.cuisine}
                        </Link>
                      </div>
                    </div>
                    <ul className="mt-2 flex-1 space-y-1 type-caption text-ink-2">
                      {p.reasons.map((r) => <li key={r} className="flex gap-1.5"><Check className="mt-0.5 size-3.5 shrink-0 text-veg" aria-hidden />{r}</li>)}
                    </ul>
                    <div className="mt-fib2 flex items-center justify-between gap-2">
                      <p className="type-subhead">
                        <span className="num font-semibold">{rupees(p.total_if_ordered_alone)}</span>
                        <span className="text-ink-2"> all in · <span className="num">{p.eta.label}</span></span>
                      </p>
                      {added[p.dish_id] === "added"
                        ? <span className="inline-flex items-center gap-1 type-subhead font-semibold text-veg"><Check className="size-4" aria-hidden />Added</span>
                        : <Button variant="secondary" onClick={() => void addPick(p.dish_id)}><Plus aria-hidden />Add<span className="sr-only"> {p.dish_name}</span></Button>}
                    </div>
                    {added[p.dish_id] && added[p.dish_id] !== "added" && <p role="alert" className="mt-2 type-caption text-blocked">{added[p.dish_id]}</p>}
                  </li>
                ))}
              </ul>
            )}
            {out.note && <p className="mt-fib2 rounded-[14px] bg-surface px-fib2 py-3 type-subhead text-ink-2">{out.note}</p>}
            {(out.opens_earliest ?? []).length > 0 && (
              <ul aria-label="Safe places that open earliest" className="mt-fib2 grid gap-fib2 md:grid-cols-3">
                {(out.opens_earliest ?? []).map((o) => (
                  <li key={o.restaurant_id} className="rounded-card bg-white p-fib2 shadow-(--shadow-card)">
                    <p className="type-headline">
                      <Link href={`/restaurants/${o.restaurant_id}`} className="underline-offset-2 hover:underline">{o.restaurant_name}</Link>
                    </p>
                    <p className="type-subhead text-ink-2">{o.cuisine}</p>
                    <p className="mt-2 type-subhead">
                      Opens <span className="num font-semibold">{o.opens_at}</span>
                      <span className="text-ink-2"> · hours <span className="num">{o.open_hours}</span></span>
                    </p>
                    <p className="mt-1 type-caption text-ink-2">
                      Safe for you: {o.dish_name}, <span className="num">{rupees(o.total_if_ordered_alone)}</span> all in
                    </p>
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-2 type-caption text-ink-2">{out.safety} &ldquo;All in&rdquo; is food + delivery + GST.</p>
          </>
        )}
      </div>
    </section>
  )
}

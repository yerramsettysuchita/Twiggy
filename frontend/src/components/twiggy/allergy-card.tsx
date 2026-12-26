"use client"
/**
 * The allergy card for the kitchen: built by the server from the Food Safety Passport when the order is placed
 * (GET /api/orders/{id}/allergy-card, services/orders.py) and attached to every order. Big, plain words a cook can
 * read at a glance ("JAIN · NO PEANUTS"), each dish with what it lists and what its name suggests, and a Print button
 * that prints only this card (the `print-card` rules in globals.css).
 */
import { useEffect, useState } from "react"
import { Printer, ShieldCheck } from "lucide-react"
import { Button } from "@/components/ds/button"
import { api, type Schemas } from "@/lib/api/client"
import { allergenLabel } from "./food-bits"

type Card = Schemas["AllergyCard"]
const DIET: Record<string, string> = { veg: "VEG", eggetarian: "EGGETARIAN", jain: "JAIN", nonveg: "NON-VEG OK" }

export function AllergyCard({ orderId }: { orderId: string }) {
  const [card, setCard] = useState<Card | null>(null)
  useEffect(() => {
    void api.GET("/api/orders/{order_id}/allergy-card", { params: { path: { order_id: orderId } } }).then(({ data }) => setCard(data ?? null))
  }, [orderId])
  if (!card) return null
  const headline = [DIET[card.diet] ?? card.diet.toUpperCase(), ...card.avoid.map((a) => `NO ${allergenLabel(a).toUpperCase()}`)].join(" · ")
  return (
    <section aria-labelledby="allergy-card" className="print-card space-y-fib2 rounded-card bg-white p-fib3 shadow-(--shadow-card) ring-2 ring-veg/40">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h2 id="allergy-card" className="flex items-center gap-1.5 type-caption font-semibold uppercase tracking-[0.06em] text-veg">
            <ShieldCheck className="size-4" aria-hidden />Allergy card for the kitchen
          </h2>
          <p className="mt-1 text-[1.375rem] font-bold leading-tight tracking-tight">{headline}</p>
        </div>
        <Button variant="tertiary" size="sm" className="print:hidden" onClick={() => window.print()}><Printer aria-hidden />Print</Button>
      </div>
      <p className="type-subhead">{card.kitchen_note}</p>
      <ul className="space-y-1 type-caption text-ink-2">
        {card.items.map((it, i) => {
          const listed = (it.allergens_listed as string[] | undefined) ?? []
          const fromName = (it.may_contain_from_name as string[] | undefined) ?? []
          return (
            <li key={i}>
              <span className="font-semibold text-ink">{String(it.quantity)} × {String(it.name)}</span>
              {listed.length ? ` · contains ${listed.map(allergenLabel).join(", ")} (listed by the restaurant)` : " · no allergens listed"}
              {fromName.length ? ` · may contain ${fromName.map(allergenLabel).join(", ")} (from the dish name)` : ""}
            </li>
          )
        })}
      </ul>
      <p className="type-caption text-ink-2">Order {card.order_id}. Saved with this order when it was placed.</p>
    </section>
  )
}

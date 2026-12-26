"use client"
import { useState } from "react"
import { ShieldX } from "lucide-react"
import type { DishView } from "@/lib/api/client"
import { type ItemOptions, type SpicePref, useCart } from "@/lib/cart"
import { dishPhoto, type Photo } from "@/lib/images"
import { cn, inr, rupees } from "@/lib/utils"
import { Button } from "@/components/ds/button"
import { cardStyles } from "@/components/ds/card"
import { Chip } from "@/components/ds/chip"
import { Price, VegMark } from "@/components/ds/food"
import { Pill } from "@/components/ds/pill"
import { Sheet, SheetContent } from "@/components/ds/sheet"
import { Stepper } from "@/components/ds/stepper"
import { AllergenChips, FoodImage, SpiceMeter } from "./food-bits"

const BADGES: Record<string, { label: string; title: string }> = {
  fair_price: { label: "Fair price", title: "At or below the median price of this dish in your city" },
}
const SIZE_ORDER = ["Regular", "Large", "Combo", "Special"]
const SPICE: [SpicePref, string][] = [["milder", "Milder"], ["as_made", "As the kitchen makes it"], ["spicier", "Spicier"]]

/** Sizes of one dish, cheapest first; a size the dataset names without a suffix ("Masala Dosa") is "Regular". */
export function sortSizes(sizes: DishView[]) {
  return [...sizes].sort((a, b) => a.price - b.price || SIZE_ORDER.indexOf(a.variant ?? "Regular") - SIZE_ORDER.indexOf(b.variant ?? "Regular") || a.id.localeCompare(b.id))
}
const sizeName = (d: DishView) => d.variant ?? "Regular"

/**
 * One dish on a menu (Premium v2, owner audit P1.10): words on the left, a square photo on the right with the ADD
 * control overlapping its bottom edge. The dataset lists portions as separate dishes ("Rasmalai", "Rasmalai
 * (Large)"); here they are one item, "from ₹X", and ADD opens a sheet to pick the size, the spice and a cooking
 * note. The cart still stores the exact dish id of the size picked, and every add goes through the cart API with
 * the same guardrails as MCP.
 *
 * Photos (owner audit P0.6): every dish shows its photo; the photo rule decides which photo, never whether one
 * appears. Dishes that are not safe for this user are listed apart, collapsed, under "Not for you" (menu page),
 * faded, with the reason, and cannot be added.
 *
 * Tags (owner audit P1.11): "Fair price" shows only when the menu marks it on a minority of its dishes (`showFair`),
 * because a badge most dishes carry says nothing; calories show in the size sheet, not on every card.
 */
export function DishCard({ sizes: given, d: single, canOrder, photo: givenPhoto, showFair = true }: {
  sizes?: DishView[]; d?: DishView; canOrder: boolean; photo?: Photo | null; showFair?: boolean
}) {
  const sizes = sortSizes(given ?? (single ? [single] : []))
  const d = sizes[0]
  const { cart, add, setQty } = useCart()
  const [msg, setMsg] = useState<{ text: string; code?: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [picking, setPicking] = useState(false)
  const multi = sizes.length > 1
  const inCart = cart?.items.filter((i) => sizes.some((s) => s.id === i.dish_id)) ?? []
  const quantity = inCart.reduce((n, i) => n + i.quantity, 0)
  const photo = givenPhoto === undefined ? dishPhoto(d.id) : givenPhoto
  const blocked = !d.safe
  const name = multi ? d.base_name : d.name

  async function onAdd(dishId = d.id, replace = false, opts?: ItemOptions) {
    setBusy(true)
    const r = await add(dishId, 1, replace, opts)
    setBusy(false)
    setMsg(r.error ? { text: r.error, code: r.code } : null)
    return !r.error
  }
  async function onChange(next: number) {
    if (next > quantity) {
      if (multi) return setPicking(true)
      return void onAdd()
    }
    // one size in the cart: step it down; several sizes: the sheet shows each size's count to change there
    if (inCart.length !== 1) return setPicking(true)
    setBusy(true)
    const error = await setQty(inCart[0].dish_id, inCart[0].quantity - (quantity - next))
    setBusy(false)
    setMsg(error ? { text: error } : null)
  }

  return (
    <article id={d.id} className={cn(cardStyles(), "flex scroll-mt-40 gap-[16px] p-[16px] target:ring-2 target:ring-accent-600", blocked && "bg-surface shadow-none")}
             aria-label={`${name}${blocked ? ", not safe for you" : ""}`}>
      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <div className="flex items-center gap-2">
          <VegMark type={d.veg_type} />
          {showFair && d.badges.filter((b) => b === "fair_price").map((b) => (
            <Pill key={b} tone="accent" size="sm" title={BADGES[b]?.title}>{BADGES[b]?.label}</Pill>
          ))}
        </div>
        <h3 className={cn("type-headline", blocked && "text-ink-2")}>{name}</h3>
        <p className="flex flex-wrap items-baseline gap-x-1.5">
          {multi && <span className="type-subhead text-ink-2">from</span>}
          <Price amount={d.price} size="sm" />
          <span className="num type-caption text-ink-2">{multi ? "from " : ""}{rupees(d.total_if_ordered_alone)} delivered with GST</span>
        </p>
        <div className="flex items-center gap-3 type-caption text-ink-2">
          <SpiceMeter level={d.spice_level} />
          {multi && <span>{sizes.length} sizes</span>}
        </div>
        <AllergenChips listed={d.allergens} fromName={d.may_contain_from_name} />
        {blocked && (
          <p className="mt-0.5 flex items-start gap-1.5 rounded-[13px] bg-blocked-tint px-2.5 py-1.5 type-caption text-blocked">
            <ShieldX className="mt-px size-4 shrink-0" aria-hidden />
            <span>{inr(d.unsafe_reasons.map((r) => r.message).join(" "))}</span>
          </p>
        )}
        {msg && (
          <div role="alert" className="rounded-[13px] bg-warning-tint px-2.5 py-1.5 type-caption text-warning">
            {msg.text}
            {msg.code === "DIFFERENT_RESTAURANT" && (
              <button className="ml-2 font-semibold underline" onClick={() => (multi ? setPicking(true) : onAdd(d.id, true))}>Start a new cart here</button>
            )}
          </div>
        )}
      </div>
      <div className="relative w-[112px] shrink-0 self-start pb-[20px] sm:w-[128px]">
        <div className="overflow-hidden rounded-[16px]" data-photo-kind={photo ? "dish" : "none"} data-photo-dish={d.id}
             data-photo-src={photo?.src} data-safe={d.safe ? "true" : "false"}>
          <FoodImage src={photo?.src} alt={name} aspect="aspect-square" category={d.category} />
        </div>
        <div className="absolute inset-x-0 bottom-0 flex justify-center">
          {blocked ? (
            <button type="button" disabled aria-label={`Unsafe: ${name} is not safe for you`}
                    className="h-9 w-[84px] rounded-full bg-white text-sm font-semibold text-blocked shadow-(--shadow-hairline) ring-1 ring-hairline">
              Unsafe
            </button>
          ) : (
            <Stepper quantity={quantity} onChange={onChange} itemName={name} busy={busy} disabled={!canOrder} size="sm" />
          )}
        </div>
        {multi && !blocked && <p className="pt-1.5 text-center text-[11px] text-ink-2">Customisable</p>}
      </div>
      {multi && !blocked && (
        <SizeSheet open={picking} onOpenChange={setPicking} sizes={sizes} name={name} canOrder={canOrder}
                   inCart={inCart} busy={busy} differentRestaurant={msg?.code === "DIFFERENT_RESTAURANT"}
                   onAdd={async (id, opts, replace) => { if (await onAdd(id, replace, opts)) setPicking(false) }} />
      )}
    </article>
  )
}

/**
 * The size sheet: pick a portion (the exact dataset dish), how spicy, and a note for the kitchen (80 characters,
 * plain text; the server refuses a note that reads like an instruction to the app). Allergy and diet rules apply
 * to the size picked, on the server, as for any add.
 */
function SizeSheet({ open, onOpenChange, sizes, name, canOrder, inCart, busy, differentRestaurant, onAdd }: {
  open: boolean; onOpenChange: (v: boolean) => void; sizes: DishView[]; name: string; canOrder: boolean
  inCart: { dish_id: string; quantity: number }[]; busy: boolean; differentRestaurant: boolean
  onAdd: (dishId: string, opts: ItemOptions, replace: boolean) => Promise<void>
}) {
  const [pick, setPick] = useState(sizes[0].id)
  const [spice, setSpice] = useState<SpicePref>("as_made")
  const [note, setNote] = useState("")
  const chosen = sizes.find((s) => s.id === pick) ?? sizes[0]
  const count = (id: string) => inCart.find((i) => i.dish_id === id)?.quantity ?? 0
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent title={name} description="Choose a size. The cart keeps the exact size you pick."
        footer={
          <Button className="w-full" disabled={!canOrder || busy}
                  onClick={() => onAdd(chosen.id, { spice_pref: spice, cooking_note: note.trim() || null }, differentRestaurant)}>
            {differentRestaurant ? "Start a new cart with this" : "Add item"} · {rupees(chosen.price)}
          </Button>
        }>
        <fieldset className="space-y-2">
          <legend className="pb-2 type-eyebrow text-ink-2">Size</legend>
          {sizes.map((s) => (
            <label key={s.id} className={cn("flex min-h-12 cursor-pointer items-center gap-3 rounded-[16px] px-[13px] py-2 ring-1 ring-hairline",
                                            pick === s.id && "ring-2 ring-accent-600")}>
              <input type="radio" name={`size-${sizes[0].id}`} value={s.id} checked={pick === s.id} onChange={() => setPick(s.id)}
                     className="size-4 accent-[var(--color-accent-600)]" />
              <span className="flex-1 type-body">{sizeName(s)}{count(s.id) > 0 && <span className="type-caption text-ink-2"> · {count(s.id)} in cart</span>}</span>
              <span className="num text-right">
                <span className="block type-body font-semibold">{rupees(s.price)}</span>
                <span className="block type-caption text-ink-2">{rupees(s.total_if_ordered_alone)} delivered</span>
              </span>
            </label>
          ))}
        </fieldset>
        <fieldset className="pt-fib3">
          <legend className="pb-2 type-eyebrow text-ink-2">Spice</legend>
          <div className="flex flex-wrap gap-2">
            {SPICE.map(([v, label]) => <Chip key={v} selected={spice === v} onClick={() => setSpice(v)}>{label}</Chip>)}
          </div>
          <p className="pt-1.5 type-caption text-ink-2">A request to the kitchen. It never changes what is safe for you.</p>
        </fieldset>
        <label className="block pt-fib3">
          <span className="block pb-2 type-eyebrow text-ink-2">Note for the kitchen (optional)</span>
          <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={80} placeholder="e.g. less oil"
                 className="h-11 w-full rounded-full bg-surface px-4 type-body outline-none ring-accent-600 focus:bg-white focus:ring-2" />
          <span className="num block pt-1 text-right type-caption text-ink-2">{note.length}/80</span>
        </label>
        {chosen.nutrition && (
          <p className="num pt-fib2 type-caption text-ink-2" title={chosen.nutrition.source_name ?? undefined}>
            {chosen.nutrition.label === "Estimated" ? "Estimated" : "Approximate"} {chosen.nutrition.kcal_low}-{chosen.nutrition.kcal_high} kcal per portion
          </p>
        )}
      </SheetContent>
    </Sheet>
  )
}

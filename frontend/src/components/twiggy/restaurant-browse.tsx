"use client"
/**
 * The filters and the card grid shared by the listing (/restaurants) and the home page's "All restaurants in
 * <city>" grid, so both send the same request to POST /api/restaurants/search (the commerce service the MCP tool
 * search_restaurants also calls) and show the same cards.
 *   - Under ₹X is the final delivered total (food + delivery + GST), never the menu price (max_total).
 *   - Veg sends diet "veg", which the server can only use to make the profile stricter, never looser; a veg or
 *     Jain profile already gets veg only, so the chip shows as on and cannot be turned off.
 *   - Places the user cannot order from now (closed, or nothing safe) sit behind one "Show anyway" line, never
 *     greyed in the grid; Safe for me drops the nothing-safe ones from that line too.
 */
import { useMemo, useState } from "react"
import { SlidersHorizontal } from "lucide-react"
import type { RestaurantCard as R, Schemas } from "@/lib/api/client"
import { featuredDishes } from "@/lib/images"
import { useSession } from "@/lib/session"
import { cn } from "@/lib/utils"
import { Chip } from "@/components/ds/chip"
import { RestaurantCard, RestaurantCardSkeleton } from "./restaurant-card"

export type Mode = NonNullable<Schemas["SearchIn"]["mode"]>
export const SORTS: { value: Mode; label: string }[] = [
  { value: "relevance", label: "Relevance" },
  { value: "fastest", label: "Fastest" },
  { value: "best_value", label: "Best value" },
  { value: "calorie_smart", label: "Calorie smart" },
  { value: "protein_forward", label: "Protein forward" },
  { value: "spice_comfort", label: "Spice comfort" },
  { value: "late_night", label: "Late night" },
  { value: "rainy_day", label: "Rainy day" },
  { value: "budget_combo", label: "Meal for a group" },
]

/** One honest sentence per sort: what it ranks by, in the words of the commerce service (services/catalog.py). */
export const MODE_NOTES: Record<Mode, string> = {
  relevance: "Open now first, then best rated, with the most dishes that fit your passport.",
  fastest: "Quickest first, by the low end of the delivery time: kitchen prep plus travel.",
  best_value: "Rating per rupee of each place's best value safe dish. “Fair price” marks dishes at or below this city's median for the same dish.",
  calorie_smart: "Lightest safe dish first, by estimated calories. Estimates are ranges, not lab measurements.",
  protein_forward: "Most protein first, by estimated grams per serving. Estimates are ranges, not lab measurements.",
  spice_comfort: "Most dishes at or below your spice comfort (set in your passport) first.",
  group_safe: "Only dishes safe for every person in the group.",
  late_night: "Only places open past midnight, quickest first.",
  rainy_day: "Comfort food first, then the shortest trip. Never a rain fee.",
  budget_combo: "One dish per person, best rated first, with the final total (food, delivery and GST) within your budget.",
}

export type Filters = { veg: boolean; rating4: boolean; under: number | null; fast: boolean; openOnly: boolean; safeOnly: boolean }
export const NO_FILTERS: Filters = { veg: false, rating4: false, under: null, fast: false, openOnly: false, safeOnly: false }
export const isFiltered = (f: Filters) => f.veg || f.rating4 || f.under !== null || f.fast || f.openOnly || f.safeOnly

/** The part of the search request the filters decide. */
export function filterBody(f: Filters) {
  return {
    diet: f.veg ? ("veg" as const) : null,
    include_closed: !f.openOnly,
    min_rating: f.rating4 ? 4 : null,
    max_total: f.under,
    max_eta: f.fast ? 30 : null,
  }
}

/** Relevance as shown: orderable first, then rating, then how many dishes are safe (breaks the server's ties). */
export function byRelevance(a: R, b: R) {
  return Number(b.can_order) - Number(a.can_order) || b.rating - a.rating || b.safe_dish_count - a.safe_dish_count
}

/** Applies the client-side part of the filters and the relevance order to a search result. */
export function shape(found: R[], f: Filters, mode: Mode) {
  const list = f.safeOnly ? found.filter((r) => r.safe_dish_count > 0) : found
  return mode === "relevance" ? [...list].sort(byRelevance) : list
}

type ChipName = "veg" | "rating4" | "under300" | "under500" | "fast" | "openOnly" | "safeOnly"

/** Sort, then the filter chips named in `chips`, then Clear once any filter is on. */
export function FilterRow({ mode, onMode, filters: f, onFilters, chips, idPrefix }: {
  mode: Mode; onMode: (m: Mode) => void; filters: Filters; onFilters: (f: Filters) => void; chips: ChipName[]; idPrefix: string
}) {
  const { profile } = useSession()
  const vegProfile = profile?.diet === "veg" || profile?.diet === "jain"
  const set = (patch: Partial<Filters>) => onFilters({ ...f, ...patch })
  const chip: Record<ChipName, React.ReactNode> = {
    veg: vegProfile
      ? <Chip key="veg" selected disabled title="Your profile already shows veg only">Veg <span className="sr-only">(on from your profile)</span></Chip>
      : <Chip key="veg" selected={f.veg} onClick={() => set({ veg: !f.veg })}>Veg</Chip>,
    rating4: <Chip key="rating4" selected={f.rating4} onClick={() => set({ rating4: !f.rating4 })}>Rating 4.0+</Chip>,
    under300: <Chip key="under300" selected={f.under === 300} onClick={() => set({ under: f.under === 300 ? null : 300 })}>Under ₹300 delivered</Chip>,
    under500: <Chip key="under500" selected={f.under === 500} onClick={() => set({ under: f.under === 500 ? null : 500 })}>Under ₹500 delivered</Chip>,
    fast: <Chip key="fast" selected={f.fast} onClick={() => set({ fast: !f.fast })}>Within 30 min</Chip>,
    openOnly: <Chip key="openOnly" selected={f.openOnly} onClick={() => set({ openOnly: !f.openOnly })}>Open now</Chip>,
    safeOnly: <Chip key="safeOnly" selected={f.safeOnly} onClick={() => set({ safeOnly: !f.safeOnly })}>Safe for me</Chip>,
  }
  return (
    // py-1 / -my-1: room for the chips' hairline ring, which a scroller would otherwise clip
    <div className="relative -my-1 flex items-center gap-2 overflow-x-auto py-1 scrollbar-none" role="group" aria-label="Filters">
      <div className="relative shrink-0">
        <label className="sr-only" htmlFor={`${idPrefix}-sort`}>Sort by</label>
        <select id={`${idPrefix}-sort`} value={mode} onChange={(e) => onMode(e.target.value as Mode)}
                className="h-10 appearance-none rounded-full bg-ink pl-4 pr-9 text-sm font-medium text-white [field-sizing:content]">
          {SORTS.map((s) => <option key={s.value} value={s.value}>Sort: {s.label}</option>)}
        </select>
        <SlidersHorizontal className="pointer-events-none absolute right-3.5 top-1/2 size-4 -translate-y-1/2 text-white" aria-hidden />
      </div>
      {chips.map((c) => chip[c])}
      {isFiltered(f) && (
        <button className="h-10 shrink-0 rounded-full px-3 text-sm font-semibold text-accent-700 hover:bg-accent-50" onClick={() => onFilters(NO_FILTERS)}>Clear</button>
      )}
    </div>
  )
}

/**
 * The grid shows only places this user can order from now. The rest are counted on one collapsed line at the end
 * (never greyed cards in the grid): closed now, or nothing on the menu fits the user's passport. "Show anyway"
 * opens them below, each card still saying why it cannot take an order.
 */
export function splitHidden(items: R[]) {
  const shown = items.filter((r) => r.can_order && r.safe_dish_count > 0)
  const closed = items.filter((r) => !r.can_order)
  const unsafe = items.filter((r) => r.can_order && r.safe_dish_count === 0)
  // places with safe dishes (closed now) first, then the ones with nothing safe: the same rule as the grid above
  const hidden = [...closed.filter((r) => r.safe_dish_count > 0), ...closed.filter((r) => r.safe_dish_count === 0), ...unsafe]
  return { shown, hidden, closed: closed.length, unsafe: unsafe.length }
}

function hiddenLine(closed: number, unsafe: number) {
  const n = closed + unsafe
  const places = `${n} place${n === 1 ? "" : "s"} hidden`
  if (!closed) return `${places} because nothing fits your passport.`
  if (!unsafe) return `${places} because ${n === 1 ? "it is" : "they are"} closed now.`
  return `${places}: ${closed} closed now, ${unsafe} where nothing fits your passport.`
}

/** "16 restaurants": the places the grid shows (the hidden ones are counted on their own line). */
export function GridCount({ items }: { items: R[] | null }) {
  if (!items) return null
  const n = splitHidden(items).shown.length
  return <p className="num type-subhead text-ink-2" aria-live="polite">{n} restaurant{n === 1 ? "" : "s"}</p>
}

/** 1, 2, 3 or 4 columns by the width the grid actually has (container queries), so it stays 4 across on a
 * wide screen and drops a column when the Genie panel is open, instead of squeezing cards. `note`: show each
 * card's mode note (the list is sorted by that mode). `avoid`: photos already used higher on the page.
 * `limit` / `phoneLimit` (the home page): show the first N cards (N = phoneLimit while the grid is narrower than
 * 32rem) and a "Show all" button for the rest, so the page does not run on for ten screens on a phone. */
export function CardGrid({ items, skeletons = 8, note = false, avoid, limit, phoneLimit }: {
  items: R[] | null; skeletons?: number; note?: boolean; avoid?: Set<string>; limit?: number; phoneLimit?: number
}) {
  const [open, setOpen] = useState(false)
  const [all, setAll] = useState(false)
  const split = useMemo(() => items && splitHidden(items), [items])
  const { profile } = useSession()
  // photos are chosen over everything on screen (shown, then hidden once opened), so none repeats needlessly
  const featured = useMemo(() => featuredDishes(split ? [...split.shown, ...split.hidden] : [], profile?.diet, avoid), [split, profile?.diet, avoid])
  const grid = "grid grid-cols-1 gap-[21px] @lg:grid-cols-2 @3xl:grid-cols-3 @5xl:grid-cols-4 @5xl:gap-x-[24px] @5xl:gap-y-[34px]"
  const shownCount = split?.shown.length ?? 0
  const cap = all || limit === undefined ? undefined : limit
  return (
    <div className="space-y-fib3">
      <ul className={grid}>
        {(split?.shown ?? Array.from({ length: skeletons }, () => null)).slice(0, cap).map((r, i) => (
          // cards rise in 40 ms apart (capped at the 9th, so a long grid never waits); instant with reduced motion
          <li key={r?.id ?? `s${i}`} className={cn(r && "reveal", !all && phoneLimit !== undefined && i >= phoneLimit && "@max-lg:hidden")}
              style={r ? { animationDelay: `${Math.min(i, 8) * 40}ms` } : undefined}>
            {r ? <RestaurantCard r={r} featured={featured[r.id]} note={note} /> : <RestaurantCardSkeleton />}
          </li>
        ))}
      </ul>
      {split && !all && shownCount > (phoneLimit ?? limit ?? Infinity) && (
        // on a wide grid the button shows only when more than `limit` cards wait; on a narrow one past `phoneLimit`
        <button onClick={() => setAll(true)}
                className={cn("min-h-11 w-full rounded-full bg-white px-fib3 type-subhead font-semibold text-accent-700 shadow-card transition-shadow hover:shadow-card-hover",
                              shownCount <= (limit ?? Infinity) && "@lg:hidden")}>
          Show all {shownCount} restaurants
        </button>
      )}
      {split && split.hidden.length > 0 && (all || shownCount <= (phoneLimit ?? limit ?? Infinity)) && (
        <div className="space-y-fib3">
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-hairline pt-fib2 type-subhead text-ink-2">
            <span>{hiddenLine(split.closed, split.unsafe)}</span>
            <button className="min-h-11 rounded-full px-2 font-semibold text-accent-700 underline-offset-4 hover:underline"
                    aria-expanded={open} onClick={() => setOpen(!open)}>
              {open ? "Hide them" : "Show anyway"}
            </button>
          </p>
          {open && (
            <ul className={grid} aria-label="Places you cannot order from now">
              {split.hidden.map((r) => <li key={r.id}><RestaurantCard r={r} featured={featured[r.id]} note={note} /></li>)}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}

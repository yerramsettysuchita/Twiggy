"use client"
/**
 * Listing: filters and sort over POST /api/restaurants/search (the same commerce service as the MCP tool).
 * "Under ₹X" means the final delivered total (food + delivery + GST), never the menu price.
 * The URL holds the state (?q=&cuisine=&mode=), so a listing can be shared or reloaded.
 * It opens with no filter on and sorted by relevance; a filter applies only when the user taps it.
 * When nothing matches, the page says why in plain words (from the API's no_match code, never the agent note)
 * and shows the 3 closest safe picks, so a search never ends on an empty page.
 */
import { Suspense, useEffect, useState } from "react"
import { usePathname, useRouter, useSearchParams } from "next/navigation"
import Link from "next/link"
import { Search, Star, X } from "lucide-react"
import { api, type RestaurantCard as R, type Schemas } from "@/lib/api/client"
import { cuisineUnavailable, useCityCuisines } from "@/lib/cuisines"
import { useSession } from "@/lib/session"
import { cn, PAGE } from "@/lib/utils"
import { Button } from "@/components/ds/button"
import { Chip } from "@/components/ds/chip"
import { EmptyState } from "@/components/ds/empty-state"
import { Tab, TabList, TabPanel, Tabs } from "@/components/ds/tabs"
import { DishCard } from "@/components/twiggy/dish-card"
import { CardGrid, FilterRow, filterBody, GridCount, isFiltered, type Mode, MODE_NOTES, NO_FILTERS, shape, splitHidden } from "@/components/twiggy/restaurant-browse"

type NoMatch = Schemas["SearchView"]["no_match"]
/**
 * Owner audit P1.13: restaurants more than NEAR_KM from the address are folded away by default ("Show farther
 * restaurants"). From the 720 address-restaurant pairs of the 36 preset addresses (5 landmarks and the centre per
 * city): 10 km keeps 81 % of pairs, the worst-placed address still sees 9 of its city's 20 restaurants, and past
 * 10 km the ride alone is over 40 minutes (x1.4 road factor at 20 km/h) and the fee is at its Rs 49 cap. Display
 * only: every restaurant in the city still delivers, and Genie and MCP see them all.
 */
const NEAR_KM = 10
type SearchDish = Schemas["SearchDish"]

/** The no-match sentence for people. The agent's note (with instructions for the model) is never shown. */
function noMatchText(code: NoMatch, what: { cuisine: string; q: string; city: string; filtered: boolean }): string {
  const subject = what.cuisine || (what.q ? `\u201c${what.q}\u201d` : "")
  switch (code) {
    case "cuisine_missing": return `No ${what.cuisine} open in ${what.city} right now.`
    case "unsafe_only": return `Nothing called ${subject} is safe for your diet and allergies in ${what.city}.`
    case "several_dishes": return `Try one dish at a time: ${subject} names more than one.`
    case "filtered_out": return `${subject} is on the menu in ${what.city}, but not within these filters.`
    case "not_found": return `We could not find ${subject} in ${what.city}.`
    default:
      return what.filtered ? `Nothing fits these filters in ${what.city} right now.`
        : `No ${subject ? `${subject} ` : ""}open in ${what.city} right now.`
  }
}

export default function RestaurantsPage() {
  return (
    <Suspense fallback={<div className={cn(PAGE, "@container pt-fib3")}><CardGrid items={null} /></div>}>
      <Listing />
    </Suspense>
  )
}

function Listing() {
  const params = useSearchParams()
  const router = useRouter()
  const path = usePathname()
  const { profile } = useSession()
  const cuisines = useCityCuisines()
  const q = params.get("q") ?? ""
  const cuisine = params.get("cuisine") ?? ""
  const mode = (params.get("mode") as Mode) || "relevance"
  // "Meal for a group" (budget_combo): how many people and the most the whole order may cost, delivered
  const people = Math.min(20, Math.max(1, Number(params.get("people")) || 2))
  const budget = Math.max(1, Number(params.get("budget")) || profile?.default_budget || 500)
  const [f, setF] = useState(NO_FILTERS)
  const [text, setText] = useState(q)
  const [items, setItems] = useState<R[] | null>(null)
  const [noMatch, setNoMatch] = useState<NoMatch>(null)
  const [dry, setDry] = useState(false)
  const [closest, setClosest] = useState<R[] | null>(null)
  // a search for food: the matching dishes first (the Dishes tab), then the restaurants that serve them
  const [dishes, setDishes] = useState<SearchDish[]>([])
  const [understood, setUnderstood] = useState<string | null>(null)
  const [tab, setTab] = useState<"dishes" | "restaurants">("dishes")
  const [showFar, setShowFar] = useState(false)
  const filtered = isFiltered(f)

  const setParam = (k: string, v: string) => {
    const next = new URLSearchParams(params)
    if (v) next.set(k, v)
    else next.delete(k)
    router.replace(`${path}?${next}`, { scroll: false })
  }
  const clearFilters = () => setF(NO_FILTERS)

  useEffect(() => {
    let live = true
    // eslint-disable-next-line react-hooks/set-state-in-effect -- show skeletons while the new filters load
    setItems(null)
    setClosest(null)
    void api.POST("/api/restaurants/search", {
      body: { query: q || null, cuisine: cuisine || null, mode, limit: 50, ...filterBody(f),
              ...(mode === "budget_combo" ? { people, budget } : {}) },
    }).then(async ({ data }) => {
      if (!live) return
      const found = data?.restaurants ?? []
      setItems(shape(found, f, mode))
      setShowFar(false)
      setNoMatch(data?.no_match ?? null)
      // only the dishes of restaurants the active chips keep, so both tabs always agree
      const kept = new Set(shape(found, f, mode).map((r) => r.id))
      setDishes((data?.dishes ?? []).filter((d) => kept.has(d.restaurant_id) && (!f.veg || d.veg_type === "veg")))
      // how the search was read ("Showing results for “biryani”", "No ice cream on these menus; showing desserts"):
      // the note is plain words only when the query was reinterpreted and something matched
      setUnderstood(data?.corrected_query && !data.no_match ? data.note ?? null : null)
      setTab("dishes")
      setDry(mode === "rainy_day" && data?.weather?.raining === false)
      if (!shape(found, f, mode).length) {
        // nothing matched: the closest safe picks are the best rated open restaurants with safe food here
        const alt = await api.POST("/api/restaurants/search", { body: { mode: "relevance", limit: 3, include_closed: false } })
        if (live) setClosest(alt.data?.restaurants ?? [])
      }
    })
    return () => {
      live = false
    }
  }, [q, cuisine, mode, people, budget, f, profile?.city, profile?.diet, profile?.allergens])

  const city = profile?.city ?? "your city"
  // the near ones first; if a search found only far kitchens, they show (never an empty page for distance alone)
  const near = items?.filter((r) => r.distance_km <= NEAR_KM) ?? null
  const far = items && near ? items.length - near.length : 0
  const listed = items && near && !showFar && near.length > 0 ? near : items
  const listedIds = new Set((listed ?? []).map((r) => r.id))
  const shownDishes = dishes.filter((d) => listedIds.has(d.restaurant_id))
  const farButton = far > 0 && near && near.length > 0 && (
    <Button variant="secondary" size="sm" onClick={() => setShowFar((v) => !v)}>
      {showFar ? `Hide the ${far} farther than ${NEAR_KM} km` : `Show ${far} farther restaurant${far === 1 ? "" : "s"} (over ${NEAR_KM} km)`}
    </Button>
  )

  return (
    <div className={cn(PAGE, "pb-fib4 pt-fib3")}>
      <header className="space-y-fib2">
        <h1 className="type-title">
          {cuisine || (q ? `\u201c${q}\u201d` : "Restaurants")} <span className="type-section font-normal text-ink-2">in {profile?.city}</span>
        </h1>
        <form role="search" onSubmit={(e) => { e.preventDefault(); setParam("q", text.trim()) }}
              className="flex h-12 max-w-2xl items-center gap-2 rounded-full bg-surface px-[18px] ring-accent-600 transition-shadow duration-(--duration-fast) focus-within:bg-white focus-within:ring-2">
          <Search className="size-5 shrink-0 text-ink-2" aria-hidden />
          <label htmlFor="list-search" className="sr-only">Search dishes or restaurants</label>
          <input id="list-search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Search a dish or a restaurant"
                 className="h-full min-w-0 flex-1 bg-transparent type-body outline-none placeholder:text-ink-2" />
          {q && (
            <button type="button" aria-label="Clear search" onClick={() => { setText(""); setParam("q", "") }}
                    className="grid size-8 place-items-center rounded-full text-ink-2 hover:bg-surface-2"><X className="size-4" /></button>
          )}
        </form>
      </header>

      {/* filters stay in reach while the grid scrolls: a glass bar under the header */}
      <div className="glass sticky top-(--header-h) z-20 -mx-[21px] mt-fib2 space-y-2 px-[21px] py-[13px] md:-mx-[34px] md:px-[34px] xl:-mx-[24px] xl:px-[24px]">
        <FilterRow idPrefix="list" mode={mode} onMode={(m) => setParam("mode", m === "relevance" ? "" : m)} filters={f} onFilters={setF}
                   chips={["veg", "rating4", "under300", "under500", "fast", "openOnly", "safeOnly"]} />
        {mode === "budget_combo" && <GroupMealFields people={people} budget={budget} onChange={(k, v) => setParam(k, String(v))} />}
        <div className="relative -my-1 flex gap-2 overflow-x-auto py-1 scrollbar-none" role="group" aria-label="Cuisine">
          {/* only cuisines with something open and safe for this user (never a greyed "None open" chip); the
              chosen one stays, so it can be turned off */}
          {(cuisines ?? []).filter((c) => cuisine === c.cuisine || !cuisineUnavailable(c, city)).map((c) => {
            const on = cuisine === c.cuisine
            return (
              <Chip key={c.cuisine} selected={on} onClick={() => setParam("cuisine", on ? "" : c.cuisine)}>
                {c.cuisine}
              </Chip>
            )
          })}
        </div>
      </div>

      <div className="mt-fib3 space-y-fib3">
        {/* P1.12: how the chosen sort works, said once above the results (not squeezed under the chips); the
            default order needs no explaining */}
        {mode !== "relevance" && <p className="max-w-2xl type-subhead text-ink-2" aria-live="polite">{MODE_NOTES[mode]}</p>}
        {dry && <p className="rounded-card bg-warning-tint px-[16px] py-[13px] type-subhead text-ink">It is not raining right now; these are comfort picks anyway.</p>}
        {items?.length === 0 ? (
          <section aria-label="No match" className="@container space-y-fib3">
            <EmptyState art="search" title={noMatchText(noMatch, { cuisine, q, city, filtered })}
                        action={filtered ? <Button variant="secondary" size="sm" onClick={clearFilters}>Clear filters</Button> : undefined}>
              We never loosen your diet or allergen rules to fill a page.
            </EmptyState>
            <h2 className="type-section">Closest safe picks</h2>
            {closest?.length === 0
              ? <p className="type-subhead text-ink-2">Nothing in {city} with safe food for you is open right now.</p>
              : <CardGrid items={closest} skeletons={3} />}
          </section>
        ) : q && dishes.length > 0 ? (
          <Tabs value={tab} onValueChange={(v) => setTab(v as "dishes" | "restaurants")} className="@container space-y-fib2">
            {understood && <p className="type-subhead text-ink-2" role="status">{understood}</p>}
            <TabList aria-label="Search results">
              <Tab value="dishes">Dishes <span className="num text-ink-2">{shownDishes.length}</span></Tab>
              <Tab value="restaurants">Restaurants <span className="num text-ink-2">{listed ? splitHidden(listed).shown.length : ""}</span></Tab>
            </TabList>
            <TabPanel value="dishes">
              <h2 className="sr-only">{shownDishes.length} dishes</h2>
              <ul className="grid gap-fib2 @3xl:grid-cols-2">
                {shownDishes.map((d) => <li key={`${d.restaurant_id}-${d.id}`}><SearchDishRow d={d} /></li>)}
              </ul>
              <div className="pt-fib2">{farButton}</div>
            </TabPanel>
            <TabPanel value="restaurants" className="space-y-fib2">
              <h2 className="sr-only">{items ? `${splitHidden(items).shown.length} restaurants` : "Loading restaurants"}</h2>
              <GridCount items={listed} />
              <CardGrid items={listed} note={mode !== "relevance"} />
              {farButton}
            </TabPanel>
          </Tabs>
        ) : (
          <section aria-labelledby="results" className="@container space-y-fib2">
            {understood && <p className="type-subhead text-ink-2" role="status">{understood}</p>}
            {/* the cards are h3 under this h2, so screen reader heading lists stay in order */}
            <h2 id="results" className="sr-only">{items ? `${splitHidden(items).shown.length} restaurants` : "Loading restaurants"}</h2>
            <GridCount items={listed} />
            <CardGrid items={listed} note={mode !== "relevance"} />
            {farButton}
          </section>
        )}
      </div>
    </div>
  )
}

/** One Dishes-tab row: which kitchen it comes from (a link to its menu), then the dish with its ADD control. */
function SearchDishRow({ d }: { d: SearchDish }) {
  return (
    <div className="space-y-1.5">
      <Link href={`/restaurants/${d.restaurant_id}#${d.id}`}
            className="flex items-center gap-1.5 rounded-full px-1 type-subhead text-ink-2 hover:text-ink focus-visible:outline-3 focus-visible:outline-accent-600">
        <span className="truncate font-medium text-ink">{d.restaurant_name}</span>
        <span aria-hidden>·</span>
        <Star className="size-3.5 fill-current" aria-hidden /><span className="num">{d.restaurant_rating.toFixed(1)}</span>
        <span aria-hidden>·</span><span className="num">{d.eta.label}</span>
        {!d.can_order && <span className="text-danger">· closed now</span>}
      </Link>
      <DishCard d={d} canOrder={d.can_order} />
    </div>
  )
}

/** The two numbers "Meal for a group" needs. Changes apply on blur or Enter, so typing does not search per key. */
function GroupMealFields({ people, budget, onChange }: { people: number; budget: number; onChange: (k: "people" | "budget", v: number) => void }) {
  const field = "h-10 w-24 rounded-full bg-white px-4 text-sm num ring-1 ring-hairline focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-accent-600"
  const commit = (k: "people" | "budget", raw: string, min: number, max: number) => {
    const v = Math.round(Number(raw))
    if (Number.isFinite(v) && v >= min && v <= max) onChange(k, v)
  }
  return (
    <div className="flex flex-wrap items-center gap-x-fib2 gap-y-2 type-subhead">
      <label className="inline-flex items-center gap-2">People
        <input key={`p${people}`} type="number" inputMode="numeric" min={1} max={20} defaultValue={people} className={field}
               onBlur={(e) => commit("people", e.target.value, 1, 20)} onKeyDown={(e) => { if (e.key === "Enter") commit("people", e.currentTarget.value, 1, 20) }} />
      </label>
      <label className="inline-flex items-center gap-2">Budget, delivered (₹)
        <input key={`b${budget}`} type="number" inputMode="numeric" min={50} max={20000} step={50} defaultValue={budget} className={field}
               onBlur={(e) => commit("budget", e.target.value, 50, 20000)} onKeyDown={(e) => { if (e.key === "Enter") commit("budget", e.currentTarget.value, 50, 20000) }} />
      </label>
    </div>
  )
}

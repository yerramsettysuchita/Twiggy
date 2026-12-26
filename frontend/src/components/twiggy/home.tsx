"use client"
/**
 * Home (signed in, "/"): a hero (greeting, one big search, the one safety line, the thali accent), the dish categories
 * ("What's on your mind?"), moods, the first restaurant rail, two compact cards (Ask Genie, Group order), collections
 * and the other rails, every restaurant in the city with a sticky filter bar (6 on a phone, 12 wider, then "Show
 * all"), and last the compact "Why Twiggy" strip. Food is shown with real photos only; the comic drawings live in
 * empty states, onboarding and the hero accent (owner, 26 Dec). Each rail and collection is one
 * discovery mode from the commerce layer (POST /api/restaurants/search with mode=...), the same service the MCP tool
 * search_restaurants calls, so every card is already checked against the user's diet and allergens. A restaurant
 * appears on at most one rail (useShelves); a rail left with fewer than 2 cards is not shown.
 */
import { useEffect, useMemo, useState } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { ArrowRight, BadgeCheck, ReceiptText, Search, ShieldCheck, Sparkles, Users } from "lucide-react"
import { api, type RestaurantCard as R, type Schemas } from "@/lib/api/client"
import { type Featured, featuredList, signatureDish } from "@/lib/images"
import { safetyLine } from "@/lib/passport"
import { useSession } from "@/lib/session"
import { useUi } from "@/lib/ui-state"
import { cn, PAGE } from "@/lib/utils"
import { RestaurantCard, RestaurantCardSkeleton } from "@/components/twiggy/restaurant-card"
import { CardGrid, FilterRow, filterBody, GridCount, NO_FILTERS, shape } from "@/components/twiggy/restaurant-browse"
import { RAIL_ITEM, RailSection } from "@/components/twiggy/rail"
import { FoodImage } from "@/components/twiggy/food-bits"
import { CategoryCarousel, useCategories } from "@/components/twiggy/category-carousel"
import { HeroThali } from "@/components/twiggy/hero/hero-thali"
import { HomeHeroLayout } from "@/components/twiggy/home-hero"
import { MoodMeal } from "./mood-meal"
import { useRotatingHint } from "@/lib/use-rotating-hint"
import { RainMode } from "./rain-mode"

type Mode = NonNullable<Schemas["SearchIn"]["mode"]>
const RAILS: { mode: Mode; title: string; blurb: string }[] = [
  { mode: "relevance", title: "Safe picks near you", blurb: "Open now, best rated, most dishes that fit your profile" },
  { mode: "best_value", title: "Best value", blurb: "Rating per rupee of the delivered total" },
  { mode: "fastest", title: "Fastest to you", blurb: "Shortest prep plus travel time" },
  { mode: "protein_forward", title: "Protein forward", blurb: "Estimated protein, labelled as an estimate" },
  { mode: "late_night", title: "Late night", blurb: "Open late with a short ETA" },
]
const COLLECTIONS: { mode: Mode; title: string; blurb: string }[] = [
  { mode: "calorie_smart", title: "Lighter plates", blurb: "Lower estimated calories" },
  { mode: "spice_comfort", title: "Easy on spice", blurb: "Mild dishes first" },
  { mode: "rainy_day", title: "Comfort food", blurb: "Warm picks with a short ETA" },
]


/** Real searches that work on Twiggy's menu data (dish names from the dataset). */
const HOME_HINTS = ["Search paneer, dosa, biryani...", "Try \u201cmasala dosa\u201d", "Try \u201cchole bhature\u201d",
  "Try \u201cveg hakka noodles\u201d", "Try \u201cgulab jamun\u201d", "Try \u201cidli sambar\u201d"] as const

export function Home() {
  const { profile } = useSession()
  const router = useRouter()
  const [q, setQ] = useState("")
  const [searchFocus, setSearchFocus] = useState(false)
  const hint = useRotatingHint(HOME_HINTS, searchFocus || !!q)
  const hour = new Date().getHours()
  const greeting = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening"
  const first = profile?.name ? `, ${profile.name.split(" ")[0]}` : ""
  const cats = useCategories()
  const shelf = useShelves()
  const photos = useShelfPhotos(shelf)

  return (
    <div className={cn(PAGE, "pb-fib5")}>
      {/* phone order (owner, 26 Dec): search, categories, moods, then restaurants within three screens; Genie and
          group orders follow as two compact cards, the "Why Twiggy" promises as one short strip near the end */}
      <HomeHeroLayout
        title={<h1 className="type-title text-balance lg:text-[3rem] lg:leading-[1.08] lg:tracking-[-0.02em]">{greeting}{first}. What would you like?</h1>}
        copy={<>
          <form role="search" onSubmit={(e) => { e.preventDefault(); router.push(`/restaurants${q.trim() ? `?q=${encodeURIComponent(q.trim())}` : ""}`) }}
                className="flex items-center gap-2 rounded-full bg-white py-1.5 pl-5 pr-1.5 shadow-card transition-shadow focus-within:shadow-card-hover focus-within:ring-2 focus-within:ring-accent-600 lg:py-2">
            <Search className="size-5 shrink-0 text-ink-2" aria-hidden />
            <label htmlFor="home-search" className="sr-only">Search dishes or restaurants</label>
            <input id="home-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={hint} onFocus={() => setSearchFocus(true)} onBlur={() => setSearchFocus(false)}
                   className="h-11 min-w-0 flex-1 bg-transparent text-[17px] outline-none placeholder:text-ink-2 lg:h-12" />
            <button type="submit" className="h-11 shrink-0 rounded-full bg-accent-600 px-5 text-[15px] font-semibold text-white shadow-button transition hover:bg-accent-700 lg:h-12 lg:px-6">Search</button>
          </form>
          <div className="flex flex-wrap items-center gap-x-fib2 gap-y-2">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-veg-tint px-3.5 py-1.5 text-[15px] font-medium text-veg">
              <ShieldCheck className="size-4" aria-hidden />{safetyLine(profile?.diet, profile?.allergens)}
            </span>
            <p className="type-caption text-ink-2">Prices are food + delivery + GST. No platform, packaging or surge fees.</p>
          </div>
          <RainMode />
        </>}
        art={<HeroThali />}
      />

      <div className="section-gap"><CategoryCarousel cats={cats} /></div>
      <MoodMeal />
      <Shelves shelf={shelf} photos={photos} />
      <AllRestaurants avoid={photos.used} />
      <WhyTwiggy />
    </div>
  )
}

/**
 * Ask Genie and Group order as two compact cards side by side (also on a phone), right after the first restaurant
 * rail: the food comes first, the two ways to order come next. A group room starts from a restaurant page
 * ("Start a group order"), so that card opens the listing.
 */
function WaysToOrder() {
  const { setGenieOpen } = useUi()
  const card = "group flex h-full min-w-0 flex-col gap-1.5 rounded-[20px] bg-white p-fib2 text-left shadow-card transition-shadow duration-(--duration-base) hover:shadow-card-hover md:flex-row md:items-center md:gap-fib3 md:p-fib3"
  const badge = "flex size-10 shrink-0 items-center justify-center rounded-full md:size-12"
  return (
    <section aria-label="Other ways to order" className="section-gap grid grid-cols-2 gap-fib2 md:gap-fib3">
      <button onClick={() => setGenieOpen(true)} className={card}>
        <span className={cn(badge, "bg-accent-50 text-accent-700")}><Sparkles className="size-5" aria-hidden /></span>
        <span className="min-w-0 flex-1">
          <span className="type-headline block">Ask Genie</span>
          <span className="type-caption block text-ink-2 md:type-subhead">&ldquo;Dinner for two under ₹600.&rdquo; Orders only after your yes.</span>
        </span>
        <ArrowRight className="hidden size-5 shrink-0 text-accent-600 transition-transform duration-(--duration-base) group-hover:translate-x-1 md:block" aria-hidden />
      </button>
      <Link href="/restaurants" className={card}>
        <span className={cn(badge, "bg-surface text-ink")}><Users className="size-5" aria-hidden /></span>
        <span className="min-w-0 flex-1">
          <span className="type-headline block">Group order</span>
          <span className="type-caption block text-ink-2 md:type-subhead">One link for the table. Pick a place, then &ldquo;Start a group order&rdquo;.</span>
        </span>
        <ArrowRight className="hidden size-5 shrink-0 text-ink-2 transition-transform duration-(--duration-base) group-hover:translate-x-1 md:block" aria-hidden />
      </Link>
    </section>
  )
}

/**
 * Why Twiggy (owner audit round 3; compact since 26 Dec): one line and four small pillars, each linking to its
 * proof on /different. No other app is named (brand rule); the promises are the ones the server enforces.
 */
const PILLARS = [
  { href: "/different#bill", icon: ReceiptText, title: "Honest bill", note: "Food + delivery + GST. Nothing else." },
  { href: "/different#safety", icon: ShieldCheck, title: "Allergies enforced", note: "Checked by the server on every add." },
  { href: "/different#ai", icon: BadgeCheck, title: "AI asks first", note: "Genie orders only after your yes." },
  { href: "/different#group", icon: Users, title: "Group orders", note: "One link, one safe menu for the table." },
] as const

function WhyTwiggy() {
  return (
    <section aria-labelledby="why-twiggy" className="section-gap space-y-fib2 rounded-[20px] bg-surface p-fib3 md:p-fib4">
      <h2 id="why-twiggy" className="type-headline text-balance md:type-section">Other apps get you food fast. Twiggy gets you food you can trust.</h2>
      <ul className="grid grid-cols-2 gap-fib1 md:grid-cols-4 md:gap-fib2">
        {PILLARS.map(({ href, icon: Icon, title, note }) => (
          <li key={href}>
            <Link href={href} className="group flex h-full items-start gap-2 rounded-[16px] bg-white p-fib2 shadow-card transition-shadow duration-(--duration-base) hover:shadow-card-hover">
              <Icon className="mt-0.5 size-4 shrink-0 text-accent-600" aria-hidden />
              <span className="min-w-0">
                <span className="type-subhead block font-semibold">{title}<span className="sr-only">: see how</span></span>
                <span className="type-caption hidden text-ink-2 md:block">{note}</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Cards per rail: one row on a desktop (4 across), so a rail is a short, distinct shelf; "See all" has the rest. */
const RAIL_SIZE = 4
/** A rail with fewer cards than this (after de-duplication) is not shown. */
const RAIL_MIN = 2

type Shelf = { rails: Record<string, R[]>; tops: Record<string, R | undefined>; counts: Record<string, number> }

/**
 * Fetches every rail and collection at once, then gives each restaurant to the first shelf that wants it, in page
 * order (Safe picks, the collections' top picks, Best value, Fastest, Protein forward, Late night), so no restaurant
 * appears twice on the home page. A collection's count stays the honest number of places that fit it.
 * Places with nothing safe for the user are left out of every shelf (the grid below lists them, last).
 */
function useShelves(): Shelf | null {
  const { profile } = useSession()
  const [found, setFound] = useState<Record<string, R[]> | null>(null)
  useEffect(() => {
    let live = true
    const modes = [...RAILS.map((r) => r.mode), ...COLLECTIONS.map((c) => c.mode)]
    void Promise.all(modes.map((mode) =>
      api.POST("/api/restaurants/search", { body: { mode, limit: 20, include_closed: false } })
        .then(({ data }) => [mode, (data?.restaurants ?? []).filter((r) => r.safe_dish_count > 0)] as const),
    )).then((all) => { if (live) setFound(Object.fromEntries(all)) })
    return () => {
      live = false
    }
  }, [profile?.city, profile?.diet, profile?.allergens])

  return useMemo(() => {
    if (!found) return null
    const used = new Set<string>()
    const take = (list: R[], n: number) => {
      const got = list.filter((r) => !used.has(r.id)).slice(0, n)
      got.forEach((r) => used.add(r.id))
      return got
    }
    const rails: Record<string, R[]> = {}
    const tops: Record<string, R | undefined> = {}
    const counts: Record<string, number> = {}
    rails[RAILS[0].mode] = take(found[RAILS[0].mode] ?? [], RAIL_SIZE)
    for (const c of COLLECTIONS) {
      counts[c.mode] = found[c.mode]?.length ?? 0
      tops[c.mode] = take(found[c.mode] ?? [], 1)[0]
    }
    for (const r of RAILS.slice(1)) rails[r.mode] = take(found[r.mode] ?? [], RAIL_SIZE)
    return { rails, tops, counts }
  }, [found])
}

type ShelfPhotos = { byId: Record<string, Featured>; used: Set<string> }

/**
 * The photos of every shelf card, picked in one pass in page order (first rail, collection tiles, other rails), so
 * no photo repeats anywhere on the home page while another safe one is left; `used` goes on to the grid below.
 * A restaurant is on at most one shelf (useShelves), so one record by id is enough.
 */
function useShelfPhotos(shelf: Shelf | null): ShelfPhotos {
  const { profile } = useSession()
  return useMemo(() => {
    if (!shelf) return { byId: {}, used: new Set<string>() }
    const visible = (mode: Mode) => (shelf.rails[mode]?.length ?? 0) >= RAIL_MIN ? shelf.rails[mode] : []
    const order = [
      ...visible(RAILS[0].mode),
      ...COLLECTIONS.map((c) => shelf.tops[c.mode]).filter((r): r is R => !!r),
      ...RAILS.slice(1).flatMap((r) => visible(r.mode)),
    ]
    const list = featuredList(order, profile?.diet)
    const byId: Record<string, Featured> = {}
    order.forEach((r, i) => { byId[r.id] = list[i] })
    return { byId, used: new Set(list.map((f) => f.photo?.src).filter((s): s is string => !!s)) }
  }, [shelf, profile?.diet])
}

function Shelves({ shelf, photos }: { shelf: Shelf | null; photos: ShelfPhotos }) {
  const rail = (r: (typeof RAILS)[number]) => {
    const items = shelf ? shelf.rails[r.mode] : null
    if (items && items.length < RAIL_MIN) return null // too few left after de-duplication: no thin shelf
    return <div key={r.mode} className="section-gap"><Rail {...r} items={items} featured={photos.byId} /></div>
  }
  return (
    <>
      {rail(RAILS[0])}
      <WaysToOrder />
      <Collections shelf={shelf} featured={photos.byId} />
      {RAILS.slice(1).map(rail)}
    </>
  )
}

/**
 * Three collections from real search results: how many places fit, pictured by the top place's best safe dish for
 * this user (the personal photo rule in lib/images.ts). The top place is the first one not already on a rail above.
 */
function Collections({ shelf, featured }: { shelf: Shelf | null; featured: Record<string, Featured> }) {
  const tiles = COLLECTIONS.filter((c) => !shelf || shelf.counts[c.mode] > 0)
  if (!tiles.length) return null
  return (
    <section aria-labelledby="collections" className="section-gap">
      <h2 id="collections" className="type-section mb-fib3">Collections</h2>
      <ul className="-mx-[21px] flex snap-x snap-mandatory gap-fib2 overflow-x-auto px-[21px] pb-1 [scrollbar-width:none] sm:mx-0 sm:grid sm:grid-cols-3 sm:gap-fib3 sm:overflow-visible sm:px-0 sm:pb-0">
        {tiles.map((c) => {
          const count = shelf?.counts[c.mode]
          const top = shelf?.tops[c.mode]
          const pick = top ? featured[top.id] : null
          return (
            <li key={c.mode} className="w-[78%] shrink-0 snap-start sm:w-auto">
              <Link href={`/restaurants?mode=${c.mode}`} className="group block overflow-hidden rounded-[20px] bg-white shadow-card transition-shadow duration-(--duration-base) hover:shadow-card-hover">
                <span className="relative block aspect-[4/3] overflow-hidden" data-photo-kind={pick?.kind} data-photo-dish={pick?.dish?.id}
                      data-photo-src={pick?.photo?.src} data-restaurant={top?.id}>
                  {shelf ? <FoodImage src={pick?.photo?.src} alt="" className="h-full w-full transition-transform duration-(--duration-slow) group-hover:scale-[1.03]" />
                         : <span className="skeleton-shimmer block h-full w-full" />}
                  <span aria-hidden className="absolute inset-0 bg-[linear-gradient(180deg,transparent_45%,rgba(0,0,0,0.6)_100%)]" />
                  <span className="absolute inset-x-0 bottom-0 p-fib2 text-white">
                    <span className="block text-[19px] font-bold leading-tight">{c.title}</span>
                    <span className="type-caption block opacity-90">{count !== undefined ? `${count} place${count === 1 ? "" : "s"} · ${c.blurb}` : c.blurb}</span>
                  </span>
                </span>
                {top && <span className="type-caption block truncate px-fib2 py-2.5 text-ink-2">Top pick: {top.name}{signatureDish(top.id) ? `, known for ${signatureDish(top.id)}` : ""}</span>}
              </Link>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

function Rail({ mode, title, blurb, items, featured }: { mode: Mode; title: string; blurb: string; items: R[] | null; featured: Record<string, Featured> }) {
  return (
    <RailSection id={`rail-${mode}`} title={title} blurb={blurb} seeAllHref={`/restaurants?mode=${mode}`}>
      {(items ?? Array.from({ length: RAIL_SIZE }, () => null)).map((r, i) => (
        // the rail's own note (best value, fastest...) is shown only inside its own rail
        <li key={r?.id ?? i} className={RAIL_ITEM}>{r ? <RestaurantCard r={r} featured={featured[r.id]} note={mode !== "relevance"} /> : <RestaurantCardSkeleton />}</li>
      ))}
    </RailSection>
  )
}

/**
 * Every restaurant in the city, below the rails, with a sticky filter bar (the listing's own filters and request,
 * components/twiggy/restaurant-browse.tsx). Places closed now or with nothing safe for the user sit behind one
 * "Show anyway" line at the end, never greyed in the grid.
 */
function AllRestaurants({ avoid }: { avoid: Set<string> }) {
  const { profile } = useSession()
  const [mode, setMode] = useState<Mode>("relevance")
  const [f, setF] = useState(NO_FILTERS)
  const [items, setItems] = useState<R[] | null>(null)
  useEffect(() => {
    let live = true
    // eslint-disable-next-line react-hooks/set-state-in-effect -- show skeletons while the new filters load
    setItems(null)
    void api.POST("/api/restaurants/search", { body: { mode, limit: 50, ...filterBody(f) } }).then(({ data }) => {
      if (live) setItems(shape(data?.restaurants ?? [], f, mode))
    })
    return () => {
      live = false
    }
  }, [mode, f, profile?.city, profile?.diet, profile?.allergens])

  return (
    <section aria-labelledby="all-restaurants" className="section-gap @container">
      <h2 id="all-restaurants" className="type-section">All restaurants in {profile?.city}</h2>
      {/* the filters stay in reach while the grid scrolls: a glass bar under the header */}
      <div className="glass sticky top-(--header-h) z-20 -mx-[21px] mt-fib2 px-[21px] py-[13px] md:-mx-[34px] md:px-[34px] xl:-mx-[24px] xl:px-[24px]">
        <FilterRow idPrefix="home" mode={mode} onMode={setMode} filters={f} onFilters={setF}
                   chips={["veg", "rating4", "under300", "fast", "safeOnly"]} />
      </div>
      <div className="mt-fib3 space-y-fib2">
        <GridCount items={items} />
        {items?.length === 0
          ? <p className="rounded-card bg-surface px-[16px] py-[13px] type-subhead text-ink">Nothing fits these filters in {profile?.city} right now. We never loosen your diet or allergen rules to fill a page.</p>
          : <CardGrid items={items} skeletons={6} note={mode !== "relevance"} avoid={avoid} limit={12} phoneLimit={6} />}
      </div>
    </section>
  )
}

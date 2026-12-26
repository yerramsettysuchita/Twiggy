"use client"
/**
 * Restaurant: the menu by category from GET /api/restaurants/{id}/menu. Every dish arrives already checked
 * against the profile (diet, listed allergens, name keywords); unsafe dishes stay visible, greyed, with the
 * reason, and the API refuses them anyway. The restaurant's own description is shown as untrusted text.
 *
 * Premium v2: the name and cuisine paint at once from static data (the prerendered restaurant list). The banner
 * photo follows the personal photo rule (lib/images.ts): only a dish that is safe for this user, else the neutral
 * cuisine photo. After a card tap it starts with the photo that card showed (handed over with the tap), so the
 * card's photo morphs into the banner in the same commit as the navigation (React <ViewTransition>), and it is
 * checked again against the menu's per-dish verdicts when the menu arrives. The cuisine leads and the signature
 * dish is named.
 *
 * Owner audit (26 Dec): one centred column (820 px) on desktop like a phone menu, an info card with rating,
 * cuisine, distance, delivery time and the delivery fee (the server's number, the same as the bill), sizes grouped
 * into one item (dish-card.tsx), and dishes that are not safe for the user collapsed at the end of each category
 * under "Not for you (N)". No developer wording on this page: the data notice lives in the API and the docs.
 */
import { use, useEffect, useRef, useState, ViewTransition } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { AlertTriangle, ArrowLeft, Bike, ChevronDown, Clock, MapPin, ShieldCheck, ShieldX, Users } from "lucide-react"
import { api, errorOf, type DishView, type Menu } from "@/lib/api/client"
import { type Featured, featuredDishes, menuPhotos, signatureDish } from "@/lib/images"
import { handedPick, morphName } from "@/lib/morph"
import og from "@/lib/og-restaurants.json"
import { useSession } from "@/lib/session"
import { closedReason, cn, PAGE, rupees } from "@/lib/utils"
import { Rating } from "@/components/ds/food"
import { Pill } from "@/components/ds/pill"
import { Skeleton, SkeletonText } from "@/components/ds/skeleton"
import { EmptyState } from "@/components/ds/empty-state"
import { DishCard, sortSizes } from "@/components/twiggy/dish-card"
import { FoodImage } from "@/components/twiggy/food-bits"

const STATIC = og as Record<string, { name: string; cuisine: string; city: string; rating: number }>
const variant = / \((Combo|Large|Regular|Special)\)$/

export default function RestaurantPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const { profile } = useSession()
  const [menu, setMenu] = useState<Menu | null>(null)
  const [missing, setMissing] = useState(false)

  useEffect(() => {
    let live = true
    void api.GET("/api/restaurants/{restaurant_id}/menu", { params: { path: { restaurant_id: id } } }).then(({ data }) => {
      if (!live) return
      if (data) setMenu(data)
      else setMissing(true)
    })
    return () => {
      live = false
    }
  }, [id, profile?.diet, profile?.allergens, profile?.city])

  const known = STATIC[id]
  if (missing) {
    return (
      <div className="mx-auto max-w-xl space-y-2 px-fib3 py-fib5 text-center">
        <h1 className="type-title">Restaurant not found</h1>
        <Link href="/restaurants" className="text-accent-700 underline">Back to restaurants</Link>
      </div>
    )
  }

  const signature = signatureDish(id)
  const dishes = menu?.categories.flatMap((c) => c.dishes) ?? []
  const signatureSafe = !menu || dishes.some((d) => d.safe && d.name.replace(variant, "") === signature)
  const closed = menu ? !menu.restaurant.can_order : false

  return (
    <div className={cn(PAGE, "max-w-[820px] px-0 pb-fib4 md:px-0 md:pt-fib3")}>
      <Banner id={id} name={menu?.restaurant.name ?? known?.name ?? ""} cuisine={menu?.restaurant.cuisine ?? known?.cuisine ?? ""}
              menu={menu} signature={signature} closed={closed} />
      <div className="space-y-fib3 px-[21px] md:px-0">
        {/* the info card: everything about this kitchen at a glance, before the menu */}
        <header className="relative z-[1] mt-fib2 space-y-2 rounded-card bg-white p-fib2 shadow-(--shadow-card) md:p-fib3">
          <div className="flex items-start gap-3">
            <div className="min-w-0 flex-1 space-y-1">
              <h1 className="type-section md:type-title">{menu?.restaurant.name ?? known?.name}</h1>
              <p className="type-subhead text-ink-2">
                {menu?.restaurant.cuisine ?? known?.cuisine}
                {signature && <> · Known for <span className="font-medium text-ink">{signature}</span>{!signatureSafe && " (not in your safe list)"}</>}
              </p>
            </div>
            {menu && <Rating value={menu.restaurant.rating} size="md" />}
          </div>
          {menu ? (
            <p className="num flex flex-wrap gap-x-4 gap-y-1.5 border-t border-hairline pt-[13px] type-subhead text-ink">
              <span className="inline-flex items-center gap-1.5"><Clock className="size-4 text-ink-2" aria-hidden />{menu.restaurant.eta.label}</span>
              <span className="inline-flex items-center gap-1.5"><MapPin className="size-4 text-ink-2" aria-hidden />{menu.restaurant.locality ? `${menu.restaurant.locality}, ${menu.restaurant.city} · ` : ""}{menu.restaurant.distance_km.toFixed(1)} km</span>
              {menu.restaurant.delivery_fee != null && (
                <span className="inline-flex items-center gap-1.5" title="₹10 + ₹3 per road km, at least ₹15 and at most ₹49; the same fee the bill shows">
                  <Bike className="size-4 text-ink-2" aria-hidden />{rupees(menu.restaurant.delivery_fee)} delivery
                </span>
              )}
              <span>{rupees(menu.restaurant.price_for_two_estimate)} for two</span>
              <span className="text-ink-2">Open {menu.restaurant.open_hours}</span>
            </p>
          ) : <Skeleton className="h-5 w-72 max-w-full" />}
          {menu && !closed && profile && !profile.is_eval && <StartGroup id={id} />}
        </header>
        {menu ? <MenuBody menu={menu} /> : <MenuSkeleton />}
      </div>
    </div>
  )
}

/**
 * "Start a group order": the host opens a shared room for this restaurant (services/groups.create_room checks it is
 * open and delivers to the host), then lands on /group/<code> to share the link and QR.
 */
function StartGroup({ id }: { id: string }) {
  const router = useRouter()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  async function start() {
    setBusy(true)
    setError("")
    const { data, error: err } = await api.POST("/api/groups", { body: { restaurant_id: id, title: "" } })
    if (data) router.push(`/group/${data.code}`)
    else {
      setError(errorOf(err).message)
      setBusy(false)
    }
  }
  return (
    <div className="pt-fib1">
      <button type="button" onClick={start} disabled={busy}
              className="inline-flex min-h-11 items-center gap-2 rounded-full bg-surface-2 px-fib3 type-subhead font-semibold text-ink transition-colors duration-(--duration-base) hover:bg-hairline disabled:opacity-60 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-accent-600">
        <Users className="size-4" aria-hidden />{busy ? "Opening the room…" : "Start a group order"}
      </button>
      {error && <p role="alert" className="pt-1 type-caption text-nonveg">{error}</p>}
    </div>
  )
}

/**
 * The banner: the same safe pick as a restaurant card (lib/images.ts featuredDishes), computed from the menu's
 * own per-dish verdicts: the signature dish when it is safe for this user, else their best rated safe dish, else
 * (nothing safe) the neutral cuisine photo. A photo handed over by the tapped card is used at once and kept only
 * if the menu confirms it is still safe. The pill names the dish in the photo, never another one.
 */
function Banner({ id, name, cuisine, menu, signature, closed }: {
  id: string; name: string; cuisine: string; menu: Menu | null; signature: string | null; closed: boolean
}) {
  const [handed] = useState(() => handedPick(id))
  const { profile } = useSession()
  let pick: Featured | null = handed
  if (menu) {
    const safe = menu.categories.flatMap((c) => c.dishes).filter((d) => d.safe).sort((a, b) => b.rating - a.rating || a.price - b.price || a.id.localeCompare(b.id))
    const stillSafe = handed && (handed.kind === "neutral" ? safe.length === 0 : !!handed.dish && safe.some((d) => d.id === handed.dish!.id))
    if (!stillSafe) {
      const oneEach = safe.filter((d, i) => safe.findIndex((x) => x.base_name === d.base_name) === i)
      pick = featuredDishes([{ id, cuisine: menu.restaurant.cuisine, safe_dish_count: safe.length, photo_dishes: oneEach }], profile?.diet)[id]
    }
  }
  const photo = pick?.photo
  const shown = pick?.dish?.name.replace(variant, "")
  const label = !pick ? null : pick.kind === "neutral" ? null : shown === signature ? `Known for ${signature}` : shown ? `${shown} · safe for you` : null
  return (
    <div className="relative overflow-hidden md:rounded-[28px]" data-photo-kind={pick?.kind ?? "pending"} data-photo-dish={pick?.dish?.id} data-photo-src={photo?.src}>
      <ViewTransition name={morphName(id)} share="morph" default="none">
        {pick ? (
          <FoodImage src={photo?.src} eager aspect="aspect-[4/3] sm:aspect-[16/9] lg:aspect-[12/5]"
                     alt={pick.dish ? `${pick.dish.name} at ${name}` : `${cuisine} food (a cuisine photo: nothing here is safe for you)`}
                     className={cn(closed && "grayscale")} />
        ) : (
          <div className="skeleton-shimmer aspect-[4/3] w-full sm:aspect-[16/9] lg:aspect-[12/5]" aria-hidden />
        )}
      </ViewTransition>
      <Link href="/restaurants" aria-label="Back to restaurants"
            className="frosted absolute left-[13px] top-[13px] grid size-11 place-items-center rounded-full text-ink shadow-(--shadow-card) transition-transform duration-(--duration-fast) active:scale-95">
        <ArrowLeft className="size-5" aria-hidden />
      </Link>
      {pick?.kind === "neutral" ? (
        <Pill tone="blocked" size="md" className="absolute bottom-[13px] left-[13px]"><ShieldX className="size-4" aria-hidden />No safe dishes for you</Pill>
      ) : label ? (
        <Pill tone="frosted" size="md" className="absolute bottom-[13px] left-[13px] max-w-[calc(100%-120px)]">{label}</Pill>
      ) : null}
      {photo?.credit && <span className="absolute bottom-1.5 right-2.5 max-w-[40%] truncate text-[10px] text-white/90 drop-shadow">{photo.credit}</span>}
    </div>
  )
}

function MenuBody({ menu }: { menu: Menu }) {
  const r = menu.restaurant
  // Batch G "Veg only": a display filter for non-veg and eggetarian profiles (it only hides dishes; safety is the
  // server's job and is unchanged). A veg or Jain profile sees veg only already, so the switch is not shown.
  const { profile } = useSession()
  const offerVeg = profile?.diet === "nonveg" || profile?.diet === "eggetarian"
  const [vegOnly, setVegOnly] = useState(false)
  // sizes of one dish are one item; safe and unsafe sizes never share an item (allergens can differ by size)
  const categories = menu.categories
    .map((c) => {
      const list = c.dishes.filter((d) => !vegOnly || d.veg_type === "veg")
      return { name: c.name, safe: groupSizes(list.filter((d) => d.safe)), unsafe: groupSizes(list.filter((d) => !d.safe)) }
    })
    .filter((c) => c.safe.length || c.unsafe.length)
  const all = categories.flatMap((c) => [...c.safe, ...c.unsafe])
  // P1.11: a "Fair price" badge most items carry tells nothing, so it shows only on a minority of this menu
  const showFair = all.filter((g) => g[0].badges.includes("fair_price")).length * 3 <= all.length
  useEffect(() => { // a link to one dish (search results: /restaurants/R001#D0001) scrolls to it once the menu is in
    const hash = window.location.hash
    if (/^#D\d{4}$/.test(hash)) document.getElementById(hash.slice(1))?.scrollIntoView({ block: "center", behavior: reduced() ? "auto" : "smooth" })
  }, [])
  const active = useScrollSpy(categories.map((c) => c.name))
  const nav = useRef<HTMLElement>(null)
  useEffect(() => { // keep the active category chip in view inside the horizontal bar
    const chip = nav.current?.querySelector<HTMLElement>('[aria-current="true"]')
    if (chip && nav.current) nav.current.scrollTo({ left: chip.offsetLeft - 21, behavior: reduced() ? "auto" : "smooth" })
  }, [active])

  return (
    <>
      {!r.can_order && (
        <p role="status" className="rounded-card bg-blocked-tint px-[16px] py-[13px] type-subhead font-medium text-blocked">
          {r.not_orderable_reason ? closedReason(r.not_orderable_reason) : "This restaurant cannot take orders right now"}. You can still browse the menu.
        </p>
      )}

      {r.description && (
        <figure className="rounded-card bg-surface px-[16px] py-[13px]">
          <figcaption className="mb-1 type-eyebrow text-ink-2">From the restaurant</figcaption>
          <blockquote className="type-subhead text-ink">{r.description}</blockquote>
          {r.injection_flags.length > 0 && (
            <p className="mt-2 flex items-start gap-1.5 type-caption text-warning">
              <AlertTriangle className="mt-px size-4 shrink-0" aria-hidden />
              We removed claims from this text that we could not stand behind. Prices, address and opening hours come from Twiggy.
            </p>
          )}
        </figure>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <Pill tone="safe" size="lg"><ShieldCheck aria-hidden />{menu.safe_count} safe for you · {menu.unsafe_count} not</Pill>
        {offerVeg && <div className="ml-auto"><Switch label="Veg only" checked={vegOnly} onChange={setVegOnly} /></div>}
      </div>

      {menu.safe_count === 0 && (
        <EmptyState art="lunchbox" title="No dish here is safe for you"
                    action={<Link href="/restaurants" className="type-subhead font-medium text-accent-700 underline-offset-4 hover:underline">See places with safe dishes</Link>}>
          Every dish on this menu breaks your diet or allergies, so none can be added. The menu stays below for reference.
        </EmptyState>
      )}

      <nav ref={nav} aria-label="Menu categories"
           className="glass sticky top-(--header-h) z-10 -mx-[21px] flex gap-2 overflow-x-auto px-[21px] py-[13px] scrollbar-none md:mx-0 md:rounded-full md:px-[13px]">
        {categories.map((c) => {
          const on = active === c.name
          return (
            <a key={c.name} href={`#cat-${c.name}`} aria-current={on ? "true" : undefined}
               onClick={(e) => {
                 e.preventDefault()
                 document.getElementById(`cat-${c.name}`)?.scrollIntoView({ behavior: reduced() ? "auto" : "smooth" })
                 history.replaceState(null, "", `#cat-${c.name}`)
               }}
               className={cn("inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full px-4 text-sm font-medium transition-colors duration-(--duration-fast)",
                             on ? "bg-ink text-white" : "bg-white text-ink ring-1 ring-hairline hover:bg-surface")}>
              {c.name} <span className={cn("num text-xs", on ? "text-white/70" : "text-ink-2")}>{c.safe.length}</span>
            </a>
          )
        })}
      </nav>

      {categories.map((c) => (
        <section key={c.name} id={`cat-${c.name}`} className="scroll-mt-36 space-y-[13px]" aria-labelledby={`h-${c.name}`}>
          <h2 id={`h-${c.name}`} className="type-section">{c.name}</h2>
          {(() => {
            // neighbours never repeat a photo when the dish has another one (lib/images.ts menuPhotos)
            const photos = menuPhotos([...c.safe, ...c.unsafe].map((g) => g[0]))
            return (
              <>
                <div className="grid gap-[13px]">
                  {c.safe.map((g) => <DishCard key={g[0].id} sizes={g} canOrder={r.can_order} photo={photos[g[0].id]} showFair={showFair} />)}
                </div>
                {c.unsafe.length > 0 && (
                  <details className="group rounded-card bg-surface">
                    <summary className="flex min-h-12 cursor-pointer list-none items-center gap-2 px-[16px] type-subhead font-medium text-ink-2 [&::-webkit-details-marker]:hidden">
                      <ShieldX className="size-4 text-blocked" aria-hidden />
                      Not for you <span className="num">({c.unsafe.length})</span>
                      <ChevronDown className="ml-auto size-4 transition-transform duration-(--duration-fast) group-open:rotate-180" aria-hidden />
                    </summary>
                    <div className="grid gap-[13px] px-[8px] pb-[8px] opacity-70">
                      {c.unsafe.map((g) => <DishCard key={g[0].id} sizes={g} canOrder={false} photo={photos[g[0].id]} showFair={false} />)}
                    </div>
                  </details>
                )}
              </>
            )
          })()}
        </section>
      ))}
    </>
  )
}

const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches

/** The category whose section is under the sticky bar (IntersectionObserver; no scroll listeners). */
function useScrollSpy(names: string[]) {
  const [active, setActive] = useState<string | null>(null)
  const key = names.join("|")
  useEffect(() => {
    const els = key.split("|").map((n) => document.getElementById(`cat-${n}`)).filter((e): e is HTMLElement => !!e)
    // which sections are inside the band under the sticky bar right now; the first of them (menu order) is active.
    // A tall section can stay in the band for a long scroll without a new event, so the state is kept here.
    const visible = new Set<string>()
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e) => (e.isIntersecting ? visible.add(e.target.id) : visible.delete(e.target.id)))
      const first = els.find((el) => visible.has(el.id))
      if (first) setActive(first.id.slice(4))
    }, { rootMargin: "-150px 0px -55% 0px" })
    els.forEach((e) => io.observe(e))
    return () => io.disconnect()
  }, [key])
  return active ?? names[0] ?? null
}

/** One item per base dish: its sizes (the dataset's Regular, Large, Combo, Special variants), cheapest first. */
function groupSizes(dishes: DishView[]): DishView[][] {
  const by = new Map<string, DishView[]>()
  for (const d of dishes) by.set(d.base_name, [...(by.get(d.base_name) ?? []), d])
  return [...by.values()].map(sortSizes)
}

function MenuSkeleton() {
  return (
    <div className="space-y-fib3" aria-busy="true" aria-label="Loading menu">
      <Skeleton className="h-16 w-full rounded-card" />
      <div className="flex gap-2">{Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-9 w-24 rounded-full" />)}</div>
      <div className="grid gap-[13px] lg:grid-cols-2">
        {Array.from({ length: 4 }, (_, i) => (
          <div key={i} className="flex gap-[16px] rounded-card bg-white p-[16px] shadow-(--shadow-card)">
            <SkeletonText lines={3} className="flex-1" />
            <Skeleton className="size-[112px] rounded-[16px]" />
          </div>
        ))}
      </div>
    </div>
  )
}

/** An on/off switch (a checkbox with role switch), the label first. */
function Switch({ label, checked, onChange }: { label: string; checked: boolean; onChange: (on: boolean) => void }) {
  return (
    <label className="inline-flex min-h-11 cursor-pointer select-none items-center gap-2.5 type-subhead">
      {label}
      <input type="checkbox" role="switch" checked={checked} onChange={(e) => onChange(e.target.checked)}
             className="relative h-7 w-12 shrink-0 cursor-pointer appearance-none rounded-full bg-surface-2 ring-1 ring-hairline transition-colors duration-(--duration-base)
                        before:absolute before:left-0.5 before:top-0.5 before:size-6 before:rounded-full before:bg-white before:shadow-(--shadow-card) before:transition-transform before:duration-(--duration-base) before:ease-(--ease-spring)
                        checked:bg-veg checked:ring-veg checked:before:translate-x-5 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-accent-600" />
    </label>
  )
}

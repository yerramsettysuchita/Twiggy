"use client"
/**
 * A dish category ("Dosa", "Paneer"...) from GET /api/categories/{id}: the places near the user that have a dish of
 * it safe for them, then those dishes grouped by place, ready to add. Everything here is orderable now; dishes that
 * break the user's diet or allergies are left out and only counted, so the page answers "what can I order".
 * Adding goes through the cart API, which applies the same guardrails as MCP (one restaurant per cart included).
 */
import { use, useEffect, useMemo, useState } from "react"
import Link from "next/link"
import { ArrowLeft, ChevronRight, ShieldCheck } from "lucide-react"
import { api, type CategoryPage, type DishView } from "@/lib/api/client"
import data from "@/lib/category-photos.json"
import { menuPhotos } from "@/lib/images"
import { safetySummary } from "@/lib/passport"
import { useSession } from "@/lib/session"
import { cn, PAGE } from "@/lib/utils"
import { Rating } from "@/components/ds/food"
import { EmptyState } from "@/components/ds/empty-state"
import { Skeleton } from "@/components/ds/skeleton"
import { DishCard } from "@/components/twiggy/dish-card"
import { CardGrid } from "@/components/twiggy/restaurant-browse"

const LABELS = Object.fromEntries(data.categories.map((c) => [c.id, c.label])) as Record<string, string>

export default function CategoryRoute({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const { profile } = useSession()
  const [page, setPage] = useState<CategoryPage | null>(null)
  const [missing, setMissing] = useState(false)
  useEffect(() => {
    let live = true
    void api.GET("/api/categories/{category_id}", { params: { path: { category_id: id } } }).then(({ data, response }) => {
      if (!live) return
      if (data) setPage(data)
      else if (response.status === 404) setMissing(true)
    })
    return () => { live = false }
  }, [id, profile?.city, profile?.diet, profile?.allergens])

  const label = page?.label ?? LABELS[id] ?? "Category"
  // dishes grouped by place, in the order of the places above
  const groups = useMemo(() => {
    if (!page) return []
    return page.restaurants.map((r) => ({ r, dishes: page.dishes.filter((d) => d.restaurant_id === r.id) })).filter((g) => g.dishes.length)
  }, [page])

  if (missing) {
    return (
      <div className={cn(PAGE, "py-fib4")}>
        <EmptyState art="search" title="No such category">
          <Link href="/" className="font-semibold text-accent-700 underline-offset-4 hover:underline">Back to home</Link>
        </EmptyState>
      </div>
    )
  }

  const places = page?.restaurants.length ?? 0
  const dishes = page?.dishes.length ?? 0
  return (
    <div className={cn(PAGE, "space-y-fib4 py-fib3 md:py-fib4")}>
      <header className="space-y-fib1">
        <Link href="/" className="inline-flex min-h-11 items-center gap-1.5 rounded-full pr-3 type-subhead font-medium text-ink-2 hover:text-ink">
          <ArrowLeft className="size-4" aria-hidden />Home
        </Link>
        <h1 className="type-title">{label}</h1>
        {page ? (
          places > 0 ? (
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1 type-subhead text-ink-2">
              <span className="num">{dishes} dish{dishes === 1 ? "" : "es"} from {places} place{places === 1 ? "" : "s"} near you.</span>
              <span className="inline-flex items-center gap-1.5 font-medium text-veg"><ShieldCheck className="size-4" aria-hidden />
                All fit your passport{profile && safetySummary(profile.diet, profile.allergens) ? ` (${safetySummary(profile.diet, profile.allergens)})` : ""}
              </span>
            </p>
          ) : null
        ) : <Skeleton className="h-5 w-72 rounded-full" />}
        {page && page.hidden_unsafe_dishes > 0 && (
          <p className="num type-caption text-ink-2">{page.hidden_unsafe_dishes} more left out because they break your diet or allergies.</p>
        )}
      </header>

      {page && places === 0 ? (
        <EmptyState art="search" title={`No ${label.toLowerCase()} near you right now`}>
          Nothing open in {page.city} has {label.toLowerCase()} that fits your passport. We never loosen your diet or allergy rules to fill a page.
        </EmptyState>
      ) : (
        <>
          <section aria-labelledby="places" className="@container space-y-fib2">
            <h2 id="places" className="type-section">Places</h2>
            <CardGrid items={page?.restaurants ?? null} skeletons={4} />
          </section>

          <section aria-labelledby="dishes" className="space-y-fib3">
            <h2 id="dishes" className="type-section">Dishes</h2>
            {!page && <Skeleton className="h-40 rounded-card" />}
            {groups.map(({ r, dishes: list }) => <Group key={r.id} id={r.id} name={r.name} cuisine={r.cuisine} rating={r.rating} eta={r.eta.label} dishes={list} />)}
          </section>
        </>
      )}
    </div>
  )
}

function Group({ id, name, cuisine, rating, eta, dishes }: { id: string; name: string; cuisine: string; rating: number; eta: string; dishes: DishView[] }) {
  const photos = useMemo(() => menuPhotos(dishes), [dishes])
  return (
    <section aria-label={name} className="space-y-fib2">
      <Link href={`/restaurants/${id}`} className="group flex items-center justify-between gap-fib2 rounded-xl py-1">
        <span className="min-w-0">
          <span className="block truncate type-headline group-hover:underline">{name}</span>
          <span className="num flex items-center gap-2 type-caption text-ink-2"><Rating value={rating} /> · {eta} · {cuisine}</span>
        </span>
        <span className="flex shrink-0 items-center gap-0.5 type-subhead font-semibold text-accent-700">Full menu<ChevronRight className="size-4" aria-hidden /></span>
      </Link>
      <div className="grid gap-fib2 md:grid-cols-2">
        {dishes.map((d) => <DishCard key={d.id} d={d} canOrder photo={photos[d.id]} />)}
      </div>
    </section>
  )
}

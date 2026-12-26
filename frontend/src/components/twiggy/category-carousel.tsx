"use client"
/**
 * "What's on your mind?": the dish categories this user can order from now (GET /api/categories, built from the
 * dishes on the menus). A category with nothing open and safe in the user's city is not in the list at all, so
 * nothing here is ever greyed. Scrolls sideways with snap points: 7 tiles across on a wide screen with previous and
 * next buttons (the shared rail), a swipe on phones. Each tile opens /category/<id>.
 * Owner audit P1.8: each tile is a round crop of a real, reviewed photo of a dish in that family that this user can
 * order safely (categoryPhoto: the server's `bases` already leave out anything unsafe). A family with no reviewed
 * photo keeps the comic drawing on a brass plate (CategoryIcon). scripts/photo-safety-check.mjs checks every tile.
 */
import { useEffect, useState } from "react"
import Link from "next/link"
import { api, type Category } from "@/lib/api/client"
import { categoryPhoto } from "@/lib/images"
import { useSession } from "@/lib/session"
import { CategoryIcon } from "./category-icon"
import { RailSection } from "./rail"

// phones: 3.5 tiles (the half tile invites a swipe); then 5, 6 and 7 across by the rail's own width
const TILE = "w-[calc((100%-42px)/3.4)] shrink-0 snap-start @lg:w-[calc((100%-84px)/5)] @3xl:w-[calc((100%-105px)/6)] @5xl:w-[calc((100%-126px)/7)]"

/** The categories for this user's city and passport (null while loading). */
export function useCategories(): Category[] | null {
  const { profile } = useSession()
  const [cats, setCats] = useState<Category[] | null>(null)
  useEffect(() => {
    let live = true
    void api.GET("/api/categories").then(({ data }) => { if (live) setCats(data ?? []) })
    return () => { live = false }
  }, [profile?.city, profile?.diet, profile?.allergens])
  return cats
}

export function CategoryCarousel({ cats }: { cats: Category[] | null }) {
  if (cats && cats.length === 0) return null

  return (
    <RailSection id="categories" title="What's on your mind?">
      {(cats ?? Array.from({ length: 7 }, () => null)).map((c, i) => (
        <li key={c?.id ?? i} className={TILE}>
          {c ? (
            <Link href={`/category/${c.id}`} className="group flex flex-col items-center gap-2.5 rounded-xl p-1 text-center"
                  aria-label={`${c.label}, ${c.restaurant_count} place${c.restaurant_count === 1 ? "" : "s"}`}>
              <span className="aspect-square w-full rounded-full shadow-card ring-2 ring-transparent ring-offset-2 ring-offset-paper transition duration-(--duration-base) group-hover:ring-accent-600 group-focus-visible:ring-accent-600">
                <TileArt id={c.id} bases={c.bases} />
              </span>
              <span className="type-subhead font-semibold leading-tight">{c.label}</span>
            </Link>
          ) : (
            <span className="flex flex-col items-center gap-2.5" aria-hidden>
              <span className="skeleton-shimmer aspect-square w-full rounded-full" />
              <span className="skeleton-shimmer h-3 w-14 rounded-full" />
            </span>
          )}
        </li>
      ))}
    </RailSection>
  )
}

function TileArt({ id, bases }: { id: string; bases: string[] }) {
  const pick = categoryPhoto(bases)
  if (!pick)
    return <CategoryIcon id={id} className="block aspect-square h-full w-full rounded-full transition-transform duration-(--duration-slow) group-hover:rotate-[8deg] motion-reduce:transition-none" />
  return (
    <span data-photo-kind="category" data-photo-base={pick.base} className="block aspect-square h-full w-full overflow-hidden rounded-full bg-surface">
      {/* eslint-disable-next-line @next/next/no-img-element -- small reviewed photos from /food, already sized */}
      <img src={pick.photo.src} alt="" loading="lazy" decoding="async" width={160} height={160}
           className="h-full w-full object-cover transition-transform duration-(--duration-slow) group-hover:scale-105 motion-reduce:transition-none" />
    </span>
  )
}

"use client"
import { ViewTransition } from "react"
import Link from "next/link"
import { ShieldX } from "lucide-react"
import type { RestaurantCard as R } from "@/lib/api/client"
import { type Featured, featuredDishes } from "@/lib/images"
import { morphName, setMorphTarget, useMorphTarget } from "@/lib/morph"
import { useSession } from "@/lib/session"
import { closedReason, cn, inr, rupees } from "@/lib/utils"
import { cardStyles } from "@/components/ds/card"
import { Rating, SafetyLine } from "@/components/ds/food"
import { SkeletonCard } from "@/components/ds/skeleton"
import { FoodImage } from "./food-bits"

/**
 * One restaurant (Premium v2, after the owner's design review). A large photo with a soft bottom gradient carries
 * one bold white line: what the cheapest safe dish costs delivered (food + delivery + GST), or why the kitchen
 * cannot take an order. Below it: the name, the rail's own note when `note` is set (best value, fastest...),
 * rating and ETA, the real cuisine and distance (dataset names often promise another food), and how many dishes
 * are safe for this user.
 *
 * The photo is a dish this user can safely eat (its name is in the alt text), so a picture never shows food the
 * user must not eat, open or closed. A restaurant with nothing safe shows a neutral cuisine photo and says so on it.
 * `featured` comes from featuredDishes() over the whole rail or grid, so photos repeat only when a dish has run out.
 * Tapping the card morphs its photo into the restaurant page banner (React <ViewTransition>, see lib/morph.ts).
 */
export function RestaurantCard({ r, featured, note = false, className }: { r: R; featured?: Featured; note?: boolean; className?: string }) {
  const { profile } = useSession()
  const pick = featured ?? featuredDishes([r], profile?.diet)[r.id]
  const closed = !r.can_order
  const dish = pick.dish
  const named = useMorphTarget() === r.id
  const safe = r.safe_dish_count > 0
  const onPhoto = closed ? closedReason(r.not_orderable_reason)
    : r.cheapest_safe_total ? `From ${rupees(r.cheapest_safe_total)} delivered` : null
  return (
    <Link href={`/restaurants/${r.id}`} onClick={() => setMorphTarget(r.id, pick)}
          className={cn(cardStyles(true), "press group flex h-full flex-col focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-accent-600", className)}>
      {/* A closed card is marked by a greyscale photo and the line on it, not by fading its text (fading fails AA). */}
      <div className="relative overflow-hidden" data-photo-kind={pick.kind} data-photo-dish={dish?.id} data-photo-src={pick.photo?.src}>
        <ViewTransition name={named ? morphName(r.id) : undefined} share="morph" default="none">
          <FoodImage src={pick.photo?.src} aspect="aspect-[4/3]"
                     alt={dish ? `${dish.name} at ${r.name}` : `${r.cuisine} food (a cuisine photo: nothing here is safe for you)`}
                     className={cn("transition-transform duration-(--duration-slow) ease-(--ease-out-soft) group-hover:scale-[1.03]", closed && "grayscale")} />
        </ViewTransition>
        {/* the gradient keeps the white line at AA contrast over any photo */}
        <span aria-hidden className="pointer-events-none absolute inset-x-0 bottom-0 h-1/2 bg-[linear-gradient(180deg,transparent_0%,rgba(0,0,0,0.38)_55%,rgba(0,0,0,0.72)_100%)]" />
        {!safe ? (
          <p className="absolute inset-x-0 bottom-0 flex items-center gap-1.5 px-[16px] pb-[13px] text-[17px] font-bold leading-tight text-white">
            <ShieldX className="size-5 shrink-0" aria-hidden />No safe dishes for you
          </p>
        ) : onPhoto ? (
          <p className="num absolute inset-x-0 bottom-0 truncate px-[16px] pb-[13px] text-[19px] font-bold leading-tight tracking-[-0.01em] text-white [text-shadow:0_1px_2px_rgba(0,0,0,0.35)]">{onPhoto}</p>
        ) : null}
      </div>
      <div className="flex flex-1 flex-col gap-1 p-[16px]">
        <h3 className="truncate text-[17px] font-bold leading-snug">{r.name}</h3>
        {note && r.combo ? (
          // "Meal for a group": the actual dishes and the delivered total, so the card says exactly what fits
          <p className="type-caption font-medium text-accent-700">
            {r.combo.lines.map((l) => `${l.quantity} × ${l.name}`).join(", ")} · <span className="num">₹{r.combo.bill.total}</span> delivered
          </p>
        ) : note && r.mode_note && <p className="truncate type-caption font-medium text-accent-700">{inr(r.mode_note)}</p>}
        <p className="num flex items-center gap-1.5 type-subhead text-ink">
          <Rating value={r.rating} size="md" /><span aria-hidden className="text-ink-2">·</span><span className="whitespace-nowrap">{r.eta.label}</span>
        </p>
        <p className="num truncate type-subhead text-ink-2">{r.cuisine} · {"locality" in r && r.locality ? `${r.locality}, ` : ""}{r.distance_km.toFixed(1)} km{r.delivery_fee != null ? ` · ${rupees(r.delivery_fee)} delivery` : " away"}</p>
        <div className="mt-auto pt-1.5">
          <SafetyLine status={safe ? "safe" : "blocked"} className="text-[13px]">
            {safe ? `${r.safe_dish_count} safe dish${r.safe_dish_count === 1 ? "" : "es"} for you` : `No safe dishes for you (0 of ${r.total_dish_count})`}
          </SafetyLine>
        </div>
      </div>
    </Link>
  )
}

export function RestaurantCardSkeleton() {
  return <SkeletonCard className="h-full" />
}

/** Small food signals used on every card: diet dot, spice meter, allergen chips, photo with placeholder. */
import { PlatePlaceholder } from "./category-icon"
import { UtensilsCrossed } from "lucide-react"
import { cn } from "@/lib/utils"

const DIET = {
  veg: { label: "Vegetarian", color: "border-veg", dot: "bg-veg", shape: "rounded-full" },
  egg: { label: "Contains egg", color: "border-egg", dot: "bg-egg", shape: "rounded-full" },
  nonveg: { label: "Non-vegetarian", color: "border-nonveg", dot: "bg-nonveg", shape: "rounded-[2px] rotate-45" },
} as const

/** The Indian food-label convention: a dot in a square. Non-veg also differs in shape, not only colour. */
export function DietDot({ type, className }: { type: string; className?: string }) {
  const d = DIET[(type as keyof typeof DIET) in DIET ? (type as keyof typeof DIET) : "nonveg"]
  return (
    <span
      role="img"
      aria-label={d.label}
      title={d.label}
      className={cn("inline-flex size-4 shrink-0 items-center justify-center rounded-[3px] border-2 bg-white", d.color, className)}
    >
      <span className={cn("size-1.5", d.dot, d.shape)} />
    </span>
  )
}

export function SpiceMeter({ level }: { level: number }) {
  const label = level === 0 ? "Not spicy" : `Spice ${level} of 5`
  return (
    <span className="inline-flex items-center gap-0.5" role="img" aria-label={label} title={label}>
      {[1, 2, 3, 4, 5].map((i) => (
        <span key={i} className={cn("h-2.5 w-1.5 rounded-sm", i <= level ? "bg-nonveg" : "bg-ink-200")} />
      ))}
    </span>
  )
}

const ALLERGEN_LABEL: Record<string, string> = {
  dairy: "Dairy", gluten: "Gluten", soy: "Soy", peanut: "Peanut", tree_nut: "Tree nuts", egg: "Egg",
  shellfish: "Shellfish", fish: "Fish",
}
export const allergenLabel = (a: string) => ALLERGEN_LABEL[a] ?? a

/** "contains X (listed by the restaurant)" and "may contain X (from the dish name)" are shown differently. */
export function AllergenChips({ listed, fromName }: { listed: string[]; fromName: string[] }) {
  if (!listed.length && !fromName.length) return null
  return (
    <ul className="flex flex-wrap gap-1" aria-label="Allergens">
      {listed.map((a) => (
        <li key={`c-${a}`} className="rounded-full border border-ink-300 bg-white px-2 py-0.5 text-xs text-ink-700"
            title={`Contains ${allergenLabel(a)} (listed by the restaurant)`}>
          {allergenLabel(a)}
        </li>
      ))}
      {fromName.filter((a) => !listed.includes(a)).map((a) => (
        <li key={`m-${a}`} className="rounded-full border border-dashed border-warning bg-warning-tint px-2 py-0.5 text-xs text-warning"
            title={`May contain ${allergenLabel(a)} (from the dish name; the restaurant did not list it)`}>
          may contain {allergenLabel(a)}
        </li>
      ))}
    </ul>
  )
}

/**
 * A food photo, or a labelled placeholder when no reviewed photo shows this exact dish.
 * `aspect`: "aspect-[4/3]" for v2 cards, "aspect-square" for dish thumbnails, a wide ratio for banners (the
 * legacy 1.618:1 is the default). `eager` is for the one photo above the fold (the restaurant banner).
 */
/** A menu category's plate illustration (category-icon.tsx), for a dish with no reviewed photo of itself. */
const CATEGORY_ART: Record<string, string> = {
  "Breakfast & Tiffin": "south-indian", "Street Food & Snacks": "street-food", "Curries & Mains": "north-indian",
  "Rice & Biryani": "biryani", "Indo-Chinese": "chinese", Seafood: "seafood", "Bowls & Salads": "salads", Desserts: "desserts",
}

export function FoodImage({ src, alt, className, aspect = "aspect-golden", eager = false, category }: {
  src?: string | null; alt: string; className?: string; aspect?: string; eager?: boolean
  /** A dish's menu category: with no photo, its plate illustration stands in, labelled as an illustration */
  category?: string
}) {
  if (!src && category) {
    // owner audit P0.6: a dish always shows a picture. With no reviewed photo of this exact dish (Veg Manchurian:
    // the owner vetoed gobi manchurian photos on 25 Dec), a drawing of its dish family, never another dish's photo.
    return (
      <div className={cn(aspect, "relative grid place-items-center bg-linear-to-br from-accent-50 via-white to-surface", className)}
           role="img" aria-label={`${alt} (illustration)`} data-illustration="true">
        <PlatePlaceholder id={CATEGORY_ART[category] ?? "thali"} className="size-[72%]" />
        <span className="absolute bottom-1 right-1.5 rounded-full bg-white/90 px-1.5 text-[10px] text-ink-2">Illustration</span>
      </div>
    )
  }
  if (!src) {
    // No photo that shows this exact dish: say so plainly instead of borrowing another dish's picture.
    const label = alt.split(" at ")[0]
    return (
      <div className={cn(aspect, "flex flex-col items-center justify-center gap-1 bg-linear-to-br from-accent-50 via-white to-surface px-fib2 text-center", className)}
           role="img" aria-label={alt ? `${alt} (no photo yet)` : "No photo yet"}>
        <UtensilsCrossed aria-hidden className="size-6 text-accent-600/70" strokeWidth={1.5} />
        {label && <span className="line-clamp-2 font-display text-sm text-ink">{label}</span>}
        {label && <span className="text-[11px] text-ink-2">No photo yet</span>}
      </div>
    )
  }
  return (
    // eslint-disable-next-line @next/next/no-img-element -- local WebP files and Unsplash hotlinks, both pre-sized to 800x494
    <img src={src} alt={alt} loading={eager ? "eager" : "lazy"} decoding="async" width={800} height={494}
         fetchPriority={eager ? "high" : undefined}
         className={cn(aspect, "photo w-full object-cover", className)} />
  )
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-md bg-ink-200/70", className)} aria-hidden />
}

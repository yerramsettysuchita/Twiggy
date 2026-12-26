/**
 * EmptyState: an illustration, one sentence of what happened, one of what to do, one action.
 * Honest by design: "nothing safe is open" is said plainly, never padded with unsafe results.
 *
 * Comic identity (the comic identity notes): each drawing is an owner-generated spot picture (the asset list in the design notes,
 * spot-*.png) once it exists, and until then an original SVG in the same language: dark ink outlines of two
 * weights, flat fills from the palette (brass, steel, banana leaf, turmeric, terracotta), Indian kitchen objects.
 * No food in these drawings, so they can never show a dish the user must not eat.
 */
import { Art } from "@/components/brand/art"
import { cn } from "@/lib/utils"

type ArtName = "bowl" | "search" | "bag" | "offline" | "orders" | "bell" | "plate" | "spill" | "lunchbox"

/** which owner-generated spot picture replaces each placeholder (bowl and bell stay drawn: no spot is planned) */
const SPOT: Partial<Record<ArtName, string>> = {
  bag: "spot-empty-cart", orders: "spot-no-orders", search: "spot-no-results", lunchbox: "spot-no-safe",
  plate: "spot-404", offline: "spot-offline", spill: "spot-error",
}

export function EmptyState({ art = "bowl", title, children, action, className, headingLevel = 2 }: {
  art?: ArtName; title: string; children?: React.ReactNode; action?: React.ReactNode; className?: string; headingLevel?: 2 | 3
}) {
  const H = headingLevel === 2 ? "h2" : "h3"
  return (
    <div className={cn("ink-icons flex flex-col items-center rounded-card bg-surface px-fib4 py-fib5 text-center", className)}>
      <Spot art={art} className="h-28 w-auto" />
      <H className="mt-fib3 type-headline text-[1.1875rem]">{title}</H>
      {children && <div className="mt-1.5 max-w-sm type-subhead text-ink-2">{children}</div>}
      {action && <div className="mt-fib3">{action}</div>}
    </div>
  )
}

/** The spot picture when the owner's art exists, else the drawn placeholder. Decorative: the heading says it all. */
export function Spot({ art, className }: { art: ArtName; className?: string }) {
  const name = SPOT[art]
  const drawn = <Illustration art={art} className={className} />
  return name ? <Art name={name} alt="" sizes="(min-width: 768px) 240px, 180px" className={className} fallback={drawn} /> : drawn
}

const INK = "#2B2118"
const C = {
  curd: "#FFFDF8", brass: "#E2B65C", brassDeep: "#B8862F", steel: "#CDD0D3", steelDeep: "#A7A9AC", leaf: "#4F8A35",
  leafDeep: "#2E5E20", leafLight: "#8DB86A", chilli: "#C8361C", terracotta: "#B5533C",
  chai: "#C98B4E", cane: "#D9A866", water: "#D3E4E8", shadow: "#E8DDCB",
}

/** Original drawings on a 160 x 120 grid: a heavy ink outline (3.2) for shapes, a fine pen (1.6) for detail. */
export function Illustration({ art, className }: { art: ArtName; className?: string }) {
  const s = { stroke: INK, strokeWidth: 3.2, strokeLinecap: "round" as const, strokeLinejoin: "round" as const }
  const t = { ...s, strokeWidth: 1.6, fill: "none" }
  return (
    <svg viewBox="0 0 160 120" className={className} aria-hidden>
      <ellipse cx="80" cy="108" rx="50" ry="6" fill={C.shadow} />
      {art === "bowl" && <>{/* a brass katori, empty, with a curl of steam */}
        <path {...s} d="M36 64h88c0 22-19 38-44 38S36 86 36 64z" fill={C.brass} />
        <path {...s} d="M32 62h96" />
        <path {...t} d="M48 74c4 10 14 17 26 19" stroke={C.curd} strokeWidth={2.4} />
        <path {...t} d="M72 50c-6-6 6-10 0-18M88 50c-6-6 6-10 0-18" />
      </>}
      {art === "search" && <>{/* a brass katori upside down, a small magnifying glass beside it */}
        <path {...s} d="M34 90c0-22 16-36 38-36s38 14 38 36z" fill={C.brass} />
        <rect {...s} x="28" y="88" width="88" height="8" rx="3" fill={C.brassDeep} />
        <path {...t} d="M50 80c2-10 9-17 18-19" stroke={C.curd} strokeWidth={2.4} />
        <circle {...s} cx="126" cy="52" r="13" fill={C.curd} />
        <path {...s} d="M135 62l11 13" strokeWidth={5.5} />
        <path {...t} d="M119 47c2-3 5-5 8-5" />
      </>}
      {art === "bag" && <>{/* an empty woven cane basket beside a folded banana leaf */}
        <path {...s} d="M50 58c0-28 42-28 42 0" fill="none" />
        <path {...s} d="M36 58h70l-8 40H44z" fill={C.cane} />
        <rect {...s} x="32" y="54" width="78" height="9" rx="4" fill={C.brassDeep} />
        <path {...t} d="M40 74h62M42 86h58M52 63l-4 35M64 63l-2 35M78 63v35M92 63l2 35" />
        <path {...s} d="M108 100c6-20 18-32 36-38-2 18-14 32-36 38z" fill={C.leaf} />
        <path {...t} d="M110 98c10-12 20-24 32-34M122 86l8 2M118 92l-2-7M130 77l7 1" />
      </>}
      {art === "offline" && <>{/* a clay cup of chai beside a resting bicycle bell */}
        <path {...s} d="M42 58h44l-6 40H48z" fill={C.terracotta} />
        <ellipse {...s} cx="64" cy="58" rx="22" ry="5" fill={C.chai} />
        <path {...t} d="M56 46c-5-5 5-8 0-14M70 46c-5-5 5-8 0-14" />
        <path {...s} d="M98 92a17 17 0 0 1 34 0z" fill={C.steel} />
        <rect {...s} x="94" y="92" width="42" height="6" rx="3" fill={C.steelDeep} />
        <circle {...s} cx="115" cy="72" r="3" fill={INK} />
        <path {...t} d="M104 84c2-6 6-9 11-10" stroke={C.curd} strokeWidth={2.2} />
      </>}
      {art === "orders" && <>{/* a clean steel tiffin carrier, closed, with a sprig of curry leaves */}
        <path {...s} d="M56 40c0-18 48-18 48 0" fill="none" />
        <rect {...s} x="52" y="40" width="56" height="20" rx="6" fill={C.steel} />
        <rect {...s} x="52" y="60" width="56" height="19" rx="6" fill={C.steel} />
        <rect {...s} x="52" y="79" width="56" height="20" rx="6" fill={C.steel} />
        <path {...s} d="M47 38v62M113 38v62" />
        <path {...t} d="M60 46h30M60 66h30M60 85h30" stroke={C.curd} strokeWidth={2.2} />
        <path {...t} d="M116 102c8-6 14-14 18-24" />
        <path {...t} d="M122 96c-6-2-8-6-6-10 5 1 7 5 6 10zM128 88c-6-1-8-6-6-10 5 1 7 5 6 10zM132 80c6 0 9-4 8-9-5 0-8 4-8 9z" fill={C.leaf} />
      </>}
      {art === "lunchbox" && <>{/* a closed steel lunchbox with a small green leaf tag tied on */}
        <rect {...s} x="38" y="52" width="80" height="46" rx="9" fill={C.steel} />
        <path {...s} d="M38 66h80" />
        <rect {...s} x="54" y="61" width="9" height="10" rx="2" fill={C.steelDeep} />
        <rect {...s} x="93" y="61" width="9" height="10" rx="2" fill={C.steelDeep} />
        <path {...t} d="M46 80h46" stroke={C.curd} strokeWidth={2.2} />
        <path {...t} d="M112 56c8-6 16-6 20 2" />
        <path {...s} d="M130 58c12-6 22 0 22 12-12 4-20-2-22-12z" fill={C.leaf} />
        <path {...t} d="M132 60c6 2 12 6 16 10" stroke={C.leafLight} />
      </>}
      {art === "plate" && <g transform="translate(0 22)">{/* a banana leaf with a single grain of rice in the middle, lying on the ground */}
        <path {...s} d="M18 80c20-34 76-48 126-36-14 32-70 52-126 36z" fill={C.leaf} />
        <path {...t} d="M20 80c38-12 80-26 122-36" stroke={C.leafDeep} strokeWidth={2} />
        <path {...t} d="M46 72l-6-10M66 66l-6-12M88 60l-4-12M108 54l-2-10M50 75l4 9M72 69l6 9M94 63l6 8M116 56l6 7" stroke={C.leafDeep} />
        <ellipse {...t} cx="82" cy="66" rx="4" ry="2" transform="rotate(-18 82 66)" fill={C.curd} stroke={INK} strokeWidth={1.4} />
      </g>}
      {art === "spill" && <>{/* a tipped-over steel tumbler with a small splash of water */}
        <path {...s} d="M34 78l46-18 10 26-46 18z" fill={C.steel} />
        <ellipse {...s} cx="85" cy="73" rx="6" ry="14" transform="rotate(-21 85 73)" fill={C.steelDeep} />
        <path {...t} d="M44 84l30-12" stroke={C.curd} strokeWidth={2.2} />
        <path {...s} d="M94 92c10-6 24-4 34 2 6 4 0 10-10 9-10 0-18 4-26-1-4-3-2-8 2-10z" fill={C.water} strokeWidth={2} />
        <circle {...t} cx="120" cy="78" r="3" fill={C.water} />
        <circle {...t} cx="134" cy="86" r="2.2" fill={C.water} />
      </>}
      {art === "bell" && <>{/* a small brass bell, ringing */}
        <path {...s} d="M54 84h52l-7-10V56a19 19 0 0 0-38 0v18z" fill={C.brass} />
        <path {...s} d="M72 92a8 8 0 0 0 16 0" fill={C.brassDeep} />
        <path {...t} d="M66 58c2-6 6-9 11-10" stroke={C.curd} strokeWidth={2.2} />
        <path {...t} d="M114 40c5 5 7 10 7 16M46 40c-5 5-7 10-7 16" stroke={C.chilli} strokeWidth={2.2} />
      </>}
    </svg>
  )
}

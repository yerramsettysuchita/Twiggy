/**
 * The home hero: an illustrated thali on a banana leaf, seen exactly from above, turning once a minute.
 * The turn is a CSS transform only (no script, no WebGL). It pauses on hover and is still under
 * prefers-reduced-motion. A soft shadow and three steam wisps stay put while the plate turns.
 *
 * The art is the owner's design-assets/illustrations/hero-thali.png (via <Art>, preloaded as the page's largest
 * paint). Until that file exists, the original SVG placeholder below is drawn in the same place. It shows only
 * food that is safe for every passport: rice, dal, sambar, rasam, beans, chutney and lemon pickle.
 */
import { Art } from "@/components/brand/art"
import { cn } from "@/lib/utils"

export const HERO_ALT = "An illustrated South Indian meal on a banana leaf: rice in the middle, with dal, sambar, rasam, beans, chutney and pickle around it"

export function HeroThali({ className }: { className?: string }) {
  return (
    // overflow-clip: a turning square box reaches 1.41x its width at 45 degrees; the plate is round, so clipping to
    // the box hides only transparent corners and keeps the page from scrolling sideways on a phone
    <div className={cn("hero-stage relative mx-auto aspect-square w-full max-w-[420px] overflow-clip lg:max-w-[480px]", className)}>
      {/* the shadow does not turn: light comes from the top left, so it falls a little to the bottom right */}
      <div aria-hidden className="absolute inset-[7%] translate-x-[3%] translate-y-[5%] rounded-full bg-[radial-gradient(closest-side,rgba(110,63,34,0.28),rgba(110,63,34,0.10)_70%,transparent)] blur-md" />
      <div className="hero-turn absolute inset-0">
        <Art name="hero-thali" alt={HERO_ALT} priority sizes="(min-width: 1024px) 480px, 90vw"
             className="h-full w-full object-contain" fallback={<ThaliPlaceholder />} />
      </div>
      <Steam />
    </div>
  )
}

/** Three thin wisps over the rice, fading up and out in turn (off with reduced motion). */
function Steam() {
  return (
    <svg aria-hidden viewBox="0 0 100 100" className="pointer-events-none absolute inset-[30%] overflow-visible">
      {["M40 62c-6-8 6-12 0-20s6-12 0-20", "M50 58c-6-8 6-12 0-20s6-12 0-20", "M60 62c-6-8 6-12 0-20s6-12 0-20"].map((d) => (
        <path key={d} d={d} className="steam-wisp" fill="none" stroke="#FFFDF8" strokeWidth="3" strokeLinecap="round" opacity="0" />
      ))}
    </svg>
  )
}

const INK = "#2B2118"

/** One katori (small bowl) seen from above: a steel or brass rim, the food, a dab of light. */
function Katori({ x, y, r = 30, food, rim, fleck }: { x: number; y: number; r?: number; food: string; rim: string; fleck?: string }) {
  return (
    <g>
      <circle cx={x} cy={y} r={r} fill={rim} stroke={INK} strokeWidth="3.2" />
      <circle cx={x} cy={y} r={r - 6} fill={food} stroke={INK} strokeWidth="1.6" />
      {fleck && [[-8, -5], [6, -9], [9, 6], [-5, 9], [0, 0]].map(([dx, dy]) => (
        <circle key={`${dx},${dy}`} cx={x + dx} cy={y + dy} r="2.1" fill={fleck} />
      ))}
      <path d={`M${x - r + 9} ${y - 8}a${r - 9} ${r - 9} 0 0 1 ${r - 13} ${-(r - 17)}`} fill="none" stroke="#FFFDF8" strokeWidth="2.6" strokeLinecap="round" opacity=".7" />
    </g>
  )
}

const BOWLS: { food: string; fleck?: string }[] = [
  { food: "#E3A21A", fleck: "#B8862F" }, // dal (turmeric)
  { food: "#C8561C", fleck: "#8A2A12" }, // sambar
  { food: "#A8361E" }, // rasam
  { food: "#4F8A33", fleck: "#E3A21A" }, // beans poriyal
  { food: "#9CC77A", fleck: "#3E7A2C" }, // green chutney
  { food: "#D5501E", fleck: "#F2C14E" }, // lemon pickle
]
const round = (n: number) => Math.round(n * 10) / 10 // the same numbers on the server and in the browser

/** The placeholder art: an original drawing in the brand palette (the comic identity notes), until the owner's art exists. */
export function ThaliPlaceholder() {
  return (
    <svg role="img" aria-label={HERO_ALT} viewBox="0 0 400 400" className="h-full w-full">
      {/* the banana leaf, cut round: deep green, a pale midrib and fine veins */}
      <circle cx="200" cy="200" r="192" fill="#3E7A2C" stroke={INK} strokeWidth="5" />
      <circle cx="200" cy="200" r="186" fill="none" stroke="#5D9A3F" strokeWidth="6" />
      {Array.from({ length: 18 }, (_, i) => {
        const a = (i / 18) * Math.PI * 2
        return <line key={i} x1={round(200 + Math.cos(a) * 150)} y1={round(200 + Math.sin(a) * 150)}
                     x2={round(200 + Math.cos(a) * 184)} y2={round(200 + Math.sin(a) * 184)}
                     stroke="#8DB86B" strokeWidth="1.6" strokeLinecap="round" opacity=".7" />
      })}
      <path d="M14 200h372" stroke="#B9D98A" strokeWidth="5" strokeLinecap="round" opacity=".55" />
      {/* the brass thali */}
      <circle cx="200" cy="200" r="148" fill="#B8862F" stroke={INK} strokeWidth="4.5" />
      <circle cx="200" cy="200" r="134" fill="#D9AE58" stroke={INK} strokeWidth="2" />
      <path d="M96 150a118 118 0 0 1 70-74" fill="none" stroke="#F4D894" strokeWidth="5" strokeLinecap="round" opacity=".8" />
      {/* katoris in a ring, brass and steel in turn */}
      {BOWLS.map((b, i) => {
        const a = (i / BOWLS.length) * Math.PI * 2 - Math.PI / 2
        return <Katori key={b.food} x={round(200 + Math.cos(a) * 92)} y={round(200 + Math.sin(a) * 92)} {...b}
                       rim={i % 2 ? "#C9CBCE" : "#C99B45"} />
      })}
      {/* the rice in the middle: curd-white grains with two curry leaves */}
      <circle cx="200" cy="200" r="44" fill="#FFFDF8" stroke={INK} strokeWidth="3" />
      {Array.from({ length: 26 }, (_, i) => {
        const a = i * 2.4, d = 8 + (i % 5) * 7
        const x = round(200 + Math.cos(a) * d), y = round(200 + Math.sin(a) * d)
        return <ellipse key={i} cx={x} cy={y} rx="3.6" ry="1.5" transform={`rotate(${(i * 47) % 180} ${x} ${y})`} fill="#E8DDCB" />
      })}
      <g stroke={INK} strokeWidth="1.4">
        <ellipse cx="192" cy="196" rx="9" ry="4.5" transform="rotate(-35 192 196)" fill="#3E7A2C" />
        <ellipse cx="206" cy="192" rx="9" ry="4.5" transform="rotate(25 206 192)" fill="#4F8A33" />
      </g>
    </svg>
  )
}

/**
 * A dish category's round icon in the carousel: the owner-generated top-down drawing on a brass plate
 * (design-assets/illustrations/icon-<id>.png, the asset list in the design notes) once it exists, and until then this original
 * SVG placeholder: the same brass plate with a simple, abstract shape of the dish family in the palette.
 *
 * The placeholders are deliberately plain (a mound of rice, a katori of curry, three rounds...) so they never claim
 * an ingredient: the label under each tile says what it is, and a category only shows when the server found at
 * least one open dish in it that is safe for this user (backend/app/services/categories.py).
 */
import { Art } from "@/components/brand/art"

type Motif = "mound" | "bowl" | "rounds" | "rings" | "fold" | "roll" | "strands" | "leafy" | "squares" | "katoris" | "fish"

/** id -> [shape, main colour, accent colour] */
const ICONS: Record<string, [Motif, string, string]> = {
  biryani: ["mound", "#E7A93C", "#FFFDF8"], "fried-rice": ["mound", "#EAD9A6", "#4F8A35"], rice: ["mound", "#FFFDF8", "#E8DDCB"],
  khichdi: ["mound", "#E3C35A", "#4F8A35"], upma: ["mound", "#EADFA9", "#C8361C"],
  "north-indian": ["bowl", "#C8601C", "#FFFDF8"], dal: ["bowl", "#E3A21A", "#4F8A35"], paneer: ["bowl", "#E8823A", "#FFFDF8"],
  chicken: ["bowl", "#B5533C", "#FFFDF8"], mutton: ["bowl", "#8A3A22", "#E8DDCB"], egg: ["bowl", "#E3A21A", "#FFFDF8"],
  "chole-bhature": ["bowl", "#9A5A2A", "#E7C27A"], "pav-bhaji": ["bowl", "#C8501C", "#E7C27A"],
  idli: ["rounds", "#FFFDF8", "#E8DDCB"], "gulab-jamun": ["rounds", "#7A3A1C", "#B8862F"], rasmalai: ["rounds", "#F6E7C1", "#E3A21A"],
  "indian-sweets": ["rounds", "#F2C14E", "#C8361C"], chaat: ["rounds", "#D9A050", "#4F8A35"], vada: ["rings", "#B87332", "#F6EFE2"],
  dosa: ["fold", "#D99A3E", "#4F8A35"], paratha: ["fold", "#D9A050", "#FFFDF8"], rolls: ["roll", "#D9A050", "#4F8A35"],
  noodles: ["strands", "#E6C27A", "#C8361C"], chinese: ["strands", "#C98B4E", "#4F8A35"],
  salads: ["leafy", "#4F8A35", "#C8361C"], healthy: ["leafy", "#8DB86A", "#E3A21A"],
  brownies: ["squares", "#5A3420", "#F6EFE2"], desserts: ["squares", "#F2C14E", "#C8361C"],
  thali: ["katoris", "#FFFDF8", "#E3A21A"], "south-indian": ["katoris", "#FFFDF8", "#4F8A35"], "street-food": ["katoris", "#D9A050", "#C8361C"],
  seafood: ["fish", "#C98B4E", "#E3C35A"],
}

export function CategoryIcon({ id, className }: { id: string; className?: string }) {
  return <Art name={`icon-${id}`} alt="" sizes="(min-width: 1024px) 128px, 96px" className={className}
              fallback={<PlatePlaceholder id={id} className={className} />} />
}

const INK = "#2B2118"
const s = { stroke: INK, strokeWidth: 2, strokeLinecap: "round" as const, strokeLinejoin: "round" as const }
const t = { ...s, strokeWidth: 1.2, fill: "none" }

/** The placeholder: a brass plate seen from straight above, and the dish family's shape on it. */
export function PlatePlaceholder({ id, className }: { id: string; className?: string }) {
  const [motif, a, b] = ICONS[id] ?? ["mound", "#E8DDCB", "#B8862F"]
  return (
    <svg viewBox="0 0 100 100" className={className} aria-hidden data-placeholder={`icon-${id}`}>
      <circle {...s} cx="50" cy="50" r="47" fill="#E2B65C" strokeWidth={2.4} />
      <circle {...t} cx="50" cy="50" r="40" fill="#EFD08A" stroke="#B8862F" strokeWidth={1.4} />
      <path {...t} d="M22 34c4-7 10-12 18-15" stroke="#FFFDF8" strokeWidth={2} />
      <Shape motif={motif} a={a} b={b} />
    </svg>
  )
}

function Shape({ motif, a, b }: { motif: Motif; a: string; b: string }) {
  switch (motif) {
    case "mound": return <>
      <path {...s} d="M27 55c0-12 10-21 23-21s23 9 23 21c0 9-10 13-23 13s-23-4-23-13z" fill={a} />
      <path {...t} d="M38 47l3-1M49 42l3 1M58 49l3-1M44 56l3 1M55 59l3-1M34 58l2-1" stroke={b} strokeWidth={1.8} />
    </>
    case "bowl": return <>
      <circle {...s} cx="50" cy="50" r="23" fill="#CDD0D3" />
      <circle {...t} cx="50" cy="50" r="18" fill={a} stroke={INK} />
      <path {...t} d="M39 42c3-4 7-6 12-6" stroke="#FFFDF8" strokeWidth={1.6} />
      <rect x="44" y="49" width="5" height="5" rx="1" fill={b} /><rect x="53" y="53" width="5" height="5" rx="1" fill={b} />
      <rect x="49" y="58" width="4.5" height="4.5" rx="1" fill={b} />
    </>
    case "rounds": return <>
      {[[40, 42], [60, 42], [50, 60]].map(([x, y]) => <g key={`${x}${y}`}>
        <circle {...s} cx={x} cy={y} r="11" fill={a} />
        <path {...t} d={`M${x - 6} ${y - 3}c1-3 3-5 6-5`} stroke={b} strokeWidth={1.6} />
      </g>)}
    </>
    case "rings": return <>
      {[[40, 42], [60, 42], [50, 60]].map(([x, y]) => <g key={`${x}${y}`}>
        <circle {...s} cx={x} cy={y} r="11" fill={a} /><circle {...s} cx={x} cy={y} r="3.5" fill={b} strokeWidth={1.4} />
      </g>)}
    </>
    case "fold": return <>
      <path {...s} d="M24 62l44-28c4-2 9 4 6 8L33 70c-5 3-12-4-9-8z" fill={a} />
      <path {...t} d="M34 60l30-19M40 63l26-17" stroke="#8A5A24" />
      <circle {...s} cx="70" cy="66" r="8" fill="#CDD0D3" /><circle cx="70" cy="66" r="5" fill={b} />
    </>
    case "roll": return <>
      <rect {...s} x="26" y="40" width="48" height="20" rx="10" fill={a} transform="rotate(-20 50 50)" />
      <path {...t} d="M33 58c-3-4-3-9 0-12M45 54c-3-4-3-9 0-12" stroke="#8A5A24" transform="rotate(-20 50 50)" />
      <path {...t} d="M70 44c3 2 4 6 3 9" stroke={b} strokeWidth={2.4} transform="rotate(-20 50 50)" />
    </>
    case "strands": return <>
      <circle {...s} cx="50" cy="50" r="22" fill={a} />
      <path {...t} d="M33 46c6-5 11 4 17-1s11 4 17-1M31 54c6-5 11 4 17-1s11 4 17-1M36 62c5-4 9 3 14-1s9 3 13-1M37 38c5-4 9 3 14-1s9 3 13-1" stroke="#8A5A24" />
      <circle cx="42" cy="50" r="2" fill={b} /><circle cx="58" cy="44" r="2" fill={b} /><circle cx="55" cy="59" r="2" fill={b} />
    </>
    case "leafy": return <>
      <ellipse {...s} cx="40" cy="44" rx="13" ry="7" fill={a} transform="rotate(-30 40 44)" />
      <ellipse {...s} cx="60" cy="46" rx="13" ry="7" fill={a} transform="rotate(25 60 46)" />
      <ellipse {...s} cx="50" cy="60" rx="13" ry="7" fill={a} transform="rotate(-5 50 60)" />
      <path {...t} d="M30 50l20-12M50 40l20 12M38 60h24" stroke="#2E5E20" />
      <circle {...s} cx="50" cy="48" r="4" fill={b} strokeWidth={1.4} /><circle {...s} cx="64" cy="62" r="3" fill={b} strokeWidth={1.4} />
    </>
    case "squares": return <>
      <rect {...s} x="31" y="34" width="18" height="18" rx="3" fill={a} transform="rotate(-8 40 43)" />
      <rect {...s} x="52" y="36" width="18" height="18" rx="3" fill={a} transform="rotate(6 61 45)" />
      <rect {...s} x="41" y="55" width="18" height="18" rx="3" fill={a} transform="rotate(-3 50 64)" />
      <path {...t} d="M35 40c4 2 8 2 11 0M56 42c4 2 8 2 11 0M45 61c4 2 8 2 11 0" stroke={b} strokeWidth={1.8} />
    </>
    case "katoris": return <>
      {[[50, 27], [71, 40], [67, 64], [33, 64], [29, 40]].map(([x, y], i) => <g key={i}>
        <circle {...s} cx={x} cy={y} r="9" fill="#CDD0D3" strokeWidth={1.6} />
        <circle cx={x} cy={y} r="6" fill={["#E3A21A", "#C8601C", b, "#FFFDF8", "#9A5A2A"][i]} />
      </g>)}
      <circle {...s} cx="50" cy="50" r="9" fill={a} strokeWidth={1.6} />
    </>
    case "fish": return <>
      <path {...s} d="M24 50c10-12 30-14 44-4l10-8v24l-10-8c-14 10-34 8-44-4z" fill={a} />
      <circle cx="33" cy="48" r="1.8" fill={INK} />
      <path {...t} d="M44 42c3 5 3 11 0 16M53 42c3 5 3 11 0 16" stroke="#8A5A24" />
      <path {...s} d="M58 66c6 0 10 4 10 8H58z" fill={b} strokeWidth={1.4} />
    </>
  }
}

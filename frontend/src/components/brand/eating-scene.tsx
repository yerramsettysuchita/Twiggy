/**
 * The meal scene of the comic identity: the owner-generated eating-scene.png (the asset list in the design notes) once it exists,
 * and until then this original SVG placeholder: a banana-leaf meal on a low wooden table, seen from a high angle,
 * with katoris, a steel tumbler and a kolam on the floor. Decorative: the text beside it carries the meaning.
 * Used on the entry screens (desktop column) and on /about.
 */
import { Art } from "@/components/brand/art"

/** `bare`: no backdrop panel, so the scene sits straight on the page's paper (the entry screens) */
export function EatingScene({ className, bare = false, sizes = "(min-width: 1024px) 520px, 90vw" }: { className?: string; bare?: boolean; sizes?: string }) {
  return <Art name="eating-scene" alt="" sizes={sizes} className={className}
              fallback={<ScenePlaceholder className={className} bare={bare} />} />
}

const INK = "#2B2118"
const s = { stroke: INK, strokeWidth: 2.4, strokeLinecap: "round" as const, strokeLinejoin: "round" as const }
const t = { ...s, strokeWidth: 1.2, fill: "none" }

/** katori seen at an angle: a rim ellipse and the curry inside */
function Katori({ x, y, fill, rim = "#CDD0D3" }: { x: number; y: number; fill: string; rim?: string }) {
  return <g>
    <path {...s} d={`M${x - 17} ${y}c0 9 8 14 17 14s17-5 17-14z`} fill={rim} />
    <ellipse {...s} cx={x} cy={y} rx="17" ry="6.5" fill={rim} />
    <ellipse cx={x} cy={y + 0.5} rx="13" ry="4.5" fill={fill} />
  </g>
}

export function ScenePlaceholder({ className, bare = false }: { className?: string; bare?: boolean }) {
  const dots = Array.from({ length: 17 }, (_, i) => [48 + i * 14, 184]) // one row of pulli dots below the table
  // on its own panel the kolam is rice-flour white; straight on the paper it is drawn in a soft clay line instead
  const kolam = bare ? "#D8C3A0" : "#FFFDF8"
  return (
    // without its panel the scene is cropped to the drawing itself, so no empty band sits above the table
    <svg viewBox={bare ? "26 64 292 132" : "0 0 320 200"} className={className} aria-hidden data-placeholder="eating-scene">
      {bare
        ? <ellipse cx="160" cy="166" rx="138" ry="9" fill="#2B2118" opacity="0.07" />  /* a soft shadow: the table rests on the floor */
        : <rect x="0" y="0" width="320" height="200" rx="20" fill="#F3EADB" />}
      {/* a kolam strip on the floor in front of the table: pulli dots inside two looping lines */}
      {dots.map(([x, y]) => <circle key={`${x}-${y}`} cx={x} cy={y} r="1.6" fill={kolam} />)}
      <path d={`M41 184${" c3.5-7 10.5-7 14 0".repeat(17)}M41 184${" c3.5 7 10.5 7 14 0".repeat(17)}`} fill="none" stroke={kolam} strokeWidth="1.6" />
      {/* the low wooden table */}
      <path {...s} d="M62 70h196l26 84H36z" fill="#9A6A40" />
      <path {...s} d="M36 154h248v10H36z" fill="#7A4E2C" />
      <path {...t} d="M70 92h180M60 120h200" stroke="#7A4E2C" />
      {/* banana leaf with its midrib and veins */}
      <path {...s} d="M70 132c8-34 40-56 92-58 54-2 92 14 104 40-30 20-72 30-118 30-34 0-62-4-78-12z" fill="#4F8A35" />
      <path {...t} d="M74 130c52-24 120-38 190-20" stroke="#2E5E20" strokeWidth={1.6} />
      <path {...t} d="M100 118l-8-14M130 108l-6-16M160 102l-2-16M190 100v-14M220 102l4-12M110 124l6 12M142 118l6 14M174 114l4 14M206 112l6 12" stroke="#2E5E20" />
      {/* rice in the middle, then the katoris: dal, sambar, rasam, and poriyal straight on the leaf */}
      <path {...s} d="M136 120c0-12 14-20 30-20s30 8 30 20c0 7-14 10-30 10s-30-3-30-10z" fill="#FFFDF8" />
      <path {...t} d="M150 112l3-1M164 107l3 1M176 114l3-1M158 120l3 1" stroke="#E8DDCB" strokeWidth={1.6} />
      <Katori x={112} y={96} fill="#E3A21A" rim="#E2B65C" />
      <Katori x={214} y={92} fill="#C8601C" />
      <Katori x={240} y={118} fill="#B5533C" rim="#E2B65C" />
      <path {...s} d="M96 126c4-8 18-10 26-4 2 6-6 10-14 10-6 0-12-2-12-6z" fill="#A8B84A" />
      <path {...t} d="M200 132c8-2 14-6 18-12M206 128c-3-3-3-6 0-8 3 2 3 5 0 8zM214 122c-3-3-2-6 1-8 2 3 2 6-1 8z" fill="#2E5E20" />
      {/* a steel tumbler of water on the floor beside the table */}
      <path {...s} d="M288 116h24l-4 40h-16z" fill="#CDD0D3" />
      <ellipse {...s} cx="300" cy="116" rx="12" ry="3.6" fill="#D3E4E8" />
      <path {...t} d="M293 124l2 26" stroke="#FFFDF8" strokeWidth={2} />
    </svg>
  )
}

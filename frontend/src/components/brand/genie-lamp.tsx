/**
 * Genie's mark in the comic identity: a small brass oil lamp with a curl of smoke, inked in two pen weights.
 * Original SVG (the comic identity notes). Decorative: the text next to it always names Genie.
 */
export function GenieLamp({ className }: { className?: string }) {
  const s = { stroke: "#2B2118", strokeWidth: 2, strokeLinecap: "round" as const, strokeLinejoin: "round" as const }
  return (
    <svg viewBox="0 0 48 48" className={className} aria-hidden>
      <path {...s} fill="none" strokeWidth={1.4} stroke="#C4420E" d="M43 17c2-3-1-5 1-8s-1-5 1-7" />
      <ellipse {...s} cx="24" cy="41" rx="9" ry="2.6" fill="#B8862F" />
      <path {...s} fill="#E2B65C" d="M20 39l2-5h4l2 5z" />
      <path {...s} fill="#E2B65C" d="M7 26c0 6 7 9 17 9s15-3 17-9z" />
      <path {...s} fill="#E2B65C" d="M39 27c3-1 5-4 6-8-3 1-6 3-8 6" />
      <path {...s} fill="none" d="M8 28c-4-1-5-6-2-8 2-1 4 0 4 2" />
      <path {...s} fill="#E2B65C" d="M13 26c1-5 5-8 11-8s10 3 11 8z" />
      <circle {...s} cx="24" cy="15.5" r="2.2" fill="#B8862F" />
      <path {...s} fill="none" strokeWidth={1.2} stroke="#FFFDF8" d="M12 29c3 2 7 3 11 3" />
    </svg>
  )
}

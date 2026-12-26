/**
 * Food-specific atoms: Rating, Price, VegMark, SafetyLine.
 * Green and red appear only here (diet marks and safety); ratings use the accent star, never green.
 */
import { AlertTriangle, ShieldCheck, ShieldX, Star } from "lucide-react"
import { cn } from "@/lib/utils"

const inrFmt = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 })
export const formatInr = (n: number) => `₹${inrFmt.format(Math.round(n))}`

export function Rating({ value, count, size = "md", className }: { value: number; count?: number; size?: "sm" | "md"; className?: string }) {
  return (
    <span className={cn("num inline-flex items-center gap-1 font-semibold text-ink", size === "sm" ? "text-xs" : "text-sm", className)}
          aria-label={`Rated ${value.toFixed(1)} out of 5${count ? `, ${count} ratings` : ""}`}>
      <Star aria-hidden className={cn("fill-accent-600 text-accent-600", size === "sm" ? "size-3.5" : "size-4")} />
      {value.toFixed(1)}
      {count !== undefined && <span className="font-normal text-ink-2">({count})</span>}
    </span>
  )
}

/** Money is always ₹ with Indian digit grouping and tabular numerals. `note` labels what the amount includes. */
export function Price({ amount, was, note, size = "md", className }: {
  amount: number; was?: number; note?: string; size?: "sm" | "md" | "lg"; className?: string
}) {
  return (
    <span className={cn("num inline-flex items-baseline gap-1.5", className)}>
      <span className={cn("font-semibold text-ink", size === "sm" && "text-sm", size === "md" && "text-lg", size === "lg" && "text-2xl tracking-tight")}>
        {formatInr(amount)}
      </span>
      {was !== undefined && was > amount && <s className="text-xs text-ink-2"><span className="sr-only">was </span>{formatInr(was)}</s>}
      {note && <span className="text-xs text-ink-2">{note}</span>}
    </span>
  )
}

const DIET = {
  veg: { label: "Vegetarian", color: "#0F7B3A" },
  egg: { label: "Contains egg", color: "#A15C07" },
  nonveg: { label: "Non-vegetarian", color: "#B42318" },
} as const

/**
 * The Indian food label convention: a square outline with a filled mark. Veg is a circle, non-veg a triangle,
 * so the meaning never depends on colour alone.
 */
export function VegMark({ type, size = 16, className }: { type: string; size?: number; className?: string }) {
  const kind = (type in DIET ? type : "nonveg") as keyof typeof DIET
  const { label, color } = DIET[kind]
  return (
    <svg viewBox="0 0 16 16" width={size} height={size} className={cn("shrink-0", className)} role="img" aria-label={label}>
      <rect x="0.75" y="0.75" width="14.5" height="14.5" rx="3" fill="#fff" stroke={color} strokeWidth="1.5" />
      {kind === "nonveg" ? <path d="M8 4.2 L11.6 11 H4.4 Z" fill={color} /> : <circle cx="8" cy="8" r="3.6" fill={color} />}
    </svg>
  )
}

/**
 * One line that says whether this dish is safe for this user, and why not when it is not. "listed" allergens come
 * from the restaurant; "from the dish name" ones are our extra keyword check (they still block).
 */
export function SafetyLine({ status, children, className }: { status: "safe" | "blocked" | "may-contain"; children: React.ReactNode; className?: string }) {
  const Icon = status === "safe" ? ShieldCheck : status === "blocked" ? ShieldX : AlertTriangle
  return (
    <p className={cn("flex min-w-0 items-center gap-1.5 text-xs font-medium",
      status === "safe" && "text-veg", status === "blocked" && "text-blocked", status === "may-contain" && "text-warning", className)}>
      <Icon aria-hidden className="size-4 shrink-0" />
      <span className="truncate">{children}</span>
    </p>
  )
}

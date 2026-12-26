"use client"
/**
 * Chip: a toggle (aria-pressed) for filters and choices. A disabled chip says why, to screen readers too
 * ("None open in Pune"), instead of silently doing nothing. `menu` adds a chevron for chips that open a sheet.
 */
import { ChevronDown } from "lucide-react"
import { cn } from "@/lib/utils"

type ChipProps = Omit<React.ComponentProps<"button">, "children"> & {
  selected?: boolean
  /** shown as the tooltip and read by screen readers when the chip is disabled */
  unavailableReason?: string | null
  icon?: React.ReactNode
  count?: number
  menu?: boolean
  children: React.ReactNode
  "data-force"?: "hover" | "focus"
}

export function Chip({ selected = false, unavailableReason, icon, count, menu, className, children, disabled, ...props }: ChipProps) {
  const off = disabled || !!unavailableReason
  return (
    <button type="button" data-slot="chip" aria-pressed={menu ? undefined : selected} aria-haspopup={menu ? "dialog" : undefined}
            disabled={off} title={unavailableReason ?? undefined}
            className={cn(
              "inline-flex h-10 shrink-0 select-none items-center gap-1.5 rounded-full px-4 text-sm font-medium",
              "transition-[background-color,color,box-shadow] duration-(--duration-fast) ease-(--ease-out-soft)",
              "focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-accent-600",
              "data-[force=focus]:outline-3 data-[force=focus]:outline-offset-2 data-[force=focus]:outline-accent-600",
              "[&_svg]:size-4 [&_svg]:shrink-0",
              selected
                ? "bg-ink text-white"
                : "bg-white text-ink shadow-(--shadow-hairline) ring-1 ring-hairline hover:bg-surface data-[force=hover]:bg-surface",
              off && "cursor-not-allowed bg-transparent text-ink-2 shadow-none ring-0 outline-1 outline-dashed outline-[#AEAEB2] hover:bg-transparent",
              className,
            )} {...props}>
      {icon}
      <span>{children}</span>
      {count !== undefined && (
        <span className={cn("num rounded-full px-1.5 text-[0.75rem] leading-5", selected ? "bg-white/20" : "bg-surface")}>{count}</span>
      )}
      {menu && <ChevronDown aria-hidden />}
      {unavailableReason && <span className="sr-only"> ({unavailableReason})</span>}
    </button>
  )
}

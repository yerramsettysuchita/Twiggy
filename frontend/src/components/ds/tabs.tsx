"use client"
/**
 * Tabs on Base UI (roving focus with arrow keys, aria-selected, tab/panel wiring). The indicator slides between
 * tabs using the CSS variables Base UI sets (--active-tab-left / --active-tab-width).
 * variant "segmented": a grey track with a white thumb. variant "underline": text tabs with an accent bar.
 */
import { Tabs as BaseTabs } from "@base-ui/react/tabs"
import { cn } from "@/lib/utils"

export const Tabs = BaseTabs.Root
export const TabPanel = ({ className, ...props }: BaseTabs.Panel.Props) => (
  <BaseTabs.Panel className={cn("outline-none focus-visible:outline-3 focus-visible:outline-accent-600 data-hidden:hidden", className)} {...props} />
)

export function TabList({ variant = "segmented", className, children, ...props }: BaseTabs.List.Props & { variant?: "segmented" | "underline" }) {
  const seg = variant === "segmented"
  return (
    <BaseTabs.List data-variant={variant} className={cn(
      "group/tabs relative z-0 flex items-center",
      seg ? "w-fit gap-0.5 rounded-full bg-surface p-1" : "scrollbar-none gap-fib3 overflow-x-auto border-b border-hairline",
      className)} {...props}>
      {children}
      <BaseTabs.Indicator className={cn(
        "absolute left-0 -z-10 w-(--active-tab-width) translate-x-(--active-tab-left)",
        "transition-[translate,width] duration-(--duration-base) ease-(--ease-out-soft)",
        seg ? "top-1 h-[calc(100%-8px)] rounded-full bg-white shadow-(--shadow-card)" : "bottom-0 h-0.5 rounded-full bg-accent-600",
      )} />
    </BaseTabs.List>
  )
}

export function Tab({ className, ...props }: BaseTabs.Tab.Props) {
  return (
    <BaseTabs.Tab className={cn(
      "inline-flex h-9 shrink-0 select-none items-center justify-center gap-1.5 whitespace-nowrap px-4 text-sm font-medium text-ink-2",
      "transition-colors duration-(--duration-fast) hover:text-ink data-active:text-ink",
      "focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-accent-600 rounded-full",
      "group-data-[variant=underline]/tabs:h-11 group-data-[variant=underline]/tabs:rounded-none group-data-[variant=underline]/tabs:px-0",
      className)} {...props} />
  )
}

/**
 * Pill: a small non-interactive label (status, badge, note). Chip (chip.tsx) is the interactive one.
 * Green and red tones are reserved for diet and safety; "frosted" sits on photos.
 */
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "@/lib/utils"

export const pillStyles = cva(
  "inline-flex max-w-full items-center gap-1.5 truncate rounded-full font-medium [&_svg]:shrink-0",
  {
    variants: {
      tone: {
        neutral: "bg-surface text-ink",
        accent: "bg-accent-50 text-accent-700",
        safe: "bg-veg-tint text-veg",
        warning: "bg-warning-tint text-warning",
        blocked: "bg-blocked-tint text-blocked",
        frosted: "frosted text-ink shadow-(--shadow-hairline)",
        dark: "bg-ink/80 text-white backdrop-blur-md",
      },
      size: {
        sm: "h-6 px-2.5 text-[0.75rem] [&_svg]:size-3.5",
        md: "h-8 px-3 text-xs [&_svg]:size-4",
        lg: "h-10 px-4 text-sm [&_svg]:size-[18px]",
      },
    },
    defaultVariants: { tone: "neutral", size: "md" },
  },
)

export function Pill({ className, tone, size, ...props }: React.ComponentProps<"span"> & VariantProps<typeof pillStyles>) {
  return <span data-slot="pill" className={cn(pillStyles({ tone, size }), className)} {...props} />
}

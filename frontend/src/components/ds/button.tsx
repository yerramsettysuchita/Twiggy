/**
 * Button and IconButton. Pill shaped, 44 px tall by default (the minimum comfortable touch target).
 * `loading` keeps the width, shows a spinner and sets aria-busy. `data-force` is for the /design page only: it
 * shows a hover, pressed or focus state without a pointer.
 */
import { Button as BaseButton } from "@base-ui/react/button"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "@/lib/utils"

export const buttonStyles = cva(
  [
    "relative inline-flex shrink-0 select-none items-center justify-center gap-2 whitespace-nowrap rounded-full font-semibold",
    "transition-[background-color,color,box-shadow,transform] duration-(--duration-fast) ease-(--ease-out-soft)",
    "active:scale-[0.97] data-[force=pressed]:scale-[0.97]",
    "focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-accent-600",
    "data-[force=focus]:outline-3 data-[force=focus]:outline-offset-2 data-[force=focus]:outline-accent-600",
    "disabled:pointer-events-none disabled:not-aria-busy:opacity-40 aria-busy:cursor-progress",
    "[&_svg]:pointer-events-none [&_svg]:shrink-0",
  ],
  {
    variants: {
      variant: {
        primary: "bg-accent-600 text-white shadow-(--shadow-button) hover:bg-accent-700 data-[force=hover]:bg-accent-700",
        secondary: "bg-surface text-ink hover:bg-surface-2 data-[force=hover]:bg-surface-2",
        tertiary: "bg-white text-ink shadow-(--shadow-hairline) ring-1 ring-hairline hover:bg-surface data-[force=hover]:bg-surface",
        ghost: "text-ink hover:bg-surface data-[force=hover]:bg-surface",
        accent: "bg-accent-50 text-accent-700 hover:bg-accent-100 data-[force=hover]:bg-accent-100",
        destructive: "bg-blocked-tint text-blocked hover:bg-[#FADBD7] data-[force=hover]:bg-[#FADBD7]",
        link: "h-auto rounded-sm px-0 text-accent-600 underline-offset-4 hover:underline data-[force=hover]:underline",
      },
      size: {
        sm: "h-9 px-4 text-sm [&_svg]:size-4",
        md: "h-11 px-5 text-base [&_svg]:size-[18px]",
        lg: "h-13 px-7 text-lg [&_svg]:size-5",
      },
      block: { true: "w-full" },
    },
    compoundVariants: [{ variant: "link", className: "h-auto px-0" }],
    defaultVariants: { variant: "primary", size: "md" },
  },
)

type ButtonProps = BaseButton.Props & VariantProps<typeof buttonStyles> & {
  loading?: boolean
  "data-force"?: "hover" | "pressed" | "focus"
}

export function Button({ className, variant, size, block, loading = false, disabled, children, ...props }: ButtonProps) {
  return (
    <BaseButton data-slot="button" className={cn(buttonStyles({ variant, size, block }), className)}
                disabled={disabled || loading} aria-busy={loading || undefined} {...props}>
      {loading && <Spinner className="absolute" />}
      <span className={cn("inline-flex items-center gap-2", loading && "opacity-0")}>{children as React.ReactNode}</span>
    </BaseButton>
  )
}

const iconSizes = { sm: "size-9 [&_svg]:size-4", md: "size-11 [&_svg]:size-5", lg: "size-13 [&_svg]:size-6" }

/** A round icon-only button. `label` is required: it becomes the accessible name. */
export function IconButton({ className, variant = "secondary", size = "md", label, ...props }:
  Omit<ButtonProps, "children" | "block"> & { label: string; children: React.ReactNode }) {
  return (
    <BaseButton data-slot="icon-button" aria-label={label} title={label}
                className={cn(buttonStyles({ variant }), "px-0", iconSizes[size ?? "md"], className)} {...props} />
  )
}

export function Spinner({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={cn("size-5 animate-spin", className)} aria-hidden>
      <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeOpacity="0.25" strokeWidth="3" />
      <path d="M21 12a9 9 0 0 0-9-9" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  )
}

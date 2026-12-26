/**
 * Field and TextInput: a visible label above a 48 px input (radius 14, surface fill, accent focus ring).
 * The label is a real <label for>, so getByLabel and screen readers find the input by its words.
 * `hint` is tied to the input with aria-describedby; errors are shown by the form, in one role="alert" line.
 */
import { cn } from "@/lib/utils"

export const inputStyles = cn(
  "h-12 w-full min-w-0 rounded-[14px] bg-surface px-4 text-base text-ink outline-none",
  "ring-1 ring-transparent transition-[box-shadow,background-color] duration-(--duration-fast) ease-(--ease-out-soft)",
  "placeholder:text-ink-2 hover:bg-surface-2 focus-visible:bg-white focus-visible:ring-2 focus-visible:ring-accent-600",
  "disabled:cursor-not-allowed disabled:opacity-50",
)

export function TextInput({ className, ...props }: React.ComponentProps<"input">) {
  return <input data-slot="input" className={cn(inputStyles, className)} {...props} />
}

export function Field({ id, label, hint, children, className }: {
  id: string; label: React.ReactNode; hint?: React.ReactNode; children: React.ReactNode; className?: string
}) {
  return (
    <div className={cn("space-y-1.5", className)}>
      <label htmlFor={id} className="block type-subhead font-semibold text-ink">{label}</label>
      {children}
      {hint && <p id={`${id}-hint`} className="type-caption text-ink-2">{hint}</p>}
    </div>
  )
}

/** One-line status under a form: green for done, red for an error (role alert), amber for a note. */
export function FormNote({ tone, children, className }: { tone: "ok" | "error" | "note"; children: React.ReactNode; className?: string }) {
  return (
    <p role={tone === "error" ? "alert" : "status"}
       className={cn("rounded-[14px] px-4 py-3 type-subhead",
                     tone === "ok" && "bg-veg-tint text-veg", tone === "error" && "bg-blocked-tint text-blocked",
                     tone === "note" && "bg-warning-tint text-ink", className)}>
      {children}
    </p>
  )
}

/**
 * A real checkbox drawn as a switch (appearance none, the knob is a background gradient that slides), so it keeps
 * the checkbox role, keyboard, label click and automation `check()` with no extra element.
 */
export const switchStyles = cn(
  "relative h-7 w-12 shrink-0 cursor-pointer appearance-none rounded-full bg-[#D6C9B4]",
  "bg-[radial-gradient(circle,#fff_10px,transparent_11px)] bg-[length:28px_28px] bg-[position:0_0] bg-no-repeat",
  "transition-[background-color,background-position] duration-(--duration-base) ease-(--ease-spring)",
  "checked:bg-accent-600 checked:bg-[position:20px_0] disabled:cursor-not-allowed disabled:opacity-40",
  "focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-accent-600",
)

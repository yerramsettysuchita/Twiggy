"use client"
/**
 * Stepper: "ADD" until the first tap, then it morphs (same pill, width animates) into  −  qty  + .
 * Every control has a full accessible name ("Add one more Masala Dosa") and the quantity is announced politely.
 * The parent owns the quantity (the cart lives on the server); `busy` shows the request is in flight.
 */
import { useEffect, useRef } from "react"
import { Minus, Plus } from "lucide-react"
import { cn } from "@/lib/utils"

export function Stepper({ quantity, onChange, itemName, max = 20, busy = false, disabled = false, size = "md", className }: {
  quantity: number; onChange: (next: number) => void; itemName: string; max?: number; busy?: boolean; disabled?: boolean
  size?: "sm" | "md"; className?: string
}) {
  const open = quantity > 0
  // When ADD turns into the stepper (or back), the focused button unmounts: keep keyboard focus inside, on the
  // control that now does the same job ("+" after ADD, ADD after removing the last one).
  const root = useRef<HTMLDivElement>(null)
  const wasOpen = useRef(open)
  const touched = useRef(false) // the user just pressed something in this stepper
  useEffect(() => {
    const active = document.activeElement
    const lost = !active || active === document.body || root.current?.contains(active)
    if (wasOpen.current !== open && touched.current && lost) {
      const target = root.current?.querySelector<HTMLButtonElement>(open ? "button:last-of-type" : "button")
      target?.focus()
    }
    wasOpen.current = open
    touched.current = false
  }, [open])
  const h = size === "sm" ? "h-9" : "h-10"
  return (
    <div ref={root} className={cn("relative inline-grid", h, className)} data-slot="stepper" aria-busy={busy || undefined}
         onPointerDown={() => { touched.current = true }} onKeyDown={() => { touched.current = true }}>
      <div className={cn(
        "flex items-center overflow-hidden rounded-full bg-white font-semibold shadow-(--shadow-card) ring-1 ring-hairline",
        "transition-[width,background-color,color] duration-(--duration-base) ease-(--ease-spring)",
        open ? "w-[104px] bg-accent-600 text-white ring-accent-600" : "w-[84px] text-accent-600",
        (disabled || busy) && "opacity-60",
      )}>
        {open ? (
          <>
            <button type="button" onClick={() => onChange(quantity - 1)} disabled={disabled || busy}
                    aria-label={quantity === 1 ? `Remove ${itemName}` : `Remove one ${itemName}`}
                    className="grid h-full w-9 shrink-0 place-items-center rounded-full hover:bg-black/10 focus-visible:outline-3 focus-visible:-outline-offset-3 focus-visible:outline-white">
              <Minus className="size-4" aria-hidden />
            </button>
            <span className="num flex-1 text-center text-base" aria-live="polite">
              <span className="sr-only">{itemName}, quantity </span>{quantity}
            </span>
            <button type="button" onClick={() => onChange(quantity + 1)} disabled={disabled || busy || quantity >= max}
                    aria-label={`Add one more ${itemName}`}
                    className="grid h-full w-9 shrink-0 place-items-center rounded-full hover:bg-black/10 focus-visible:outline-3 focus-visible:-outline-offset-3 focus-visible:outline-white disabled:opacity-50">
              <Plus className="size-4" aria-hidden />
            </button>
          </>
        ) : (
          <button type="button" onClick={() => onChange(1)} disabled={disabled || busy} aria-label={`Add ${itemName}`}
                  className="h-full w-full rounded-full text-sm tracking-wide hover:bg-accent-50 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-accent-600">
            ADD
          </button>
        )}
      </div>
    </div>
  )
}

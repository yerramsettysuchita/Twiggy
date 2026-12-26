"use client"
/**
 * The "Not verified · SMS codes coming soon" chip (owner audit round 3): short on screen, the reason only on tap.
 * The chip is itself the button for its explanation (a disclosure: touch, keyboard and screen reader alike); the
 * button around it is 44 px tall for touch. Used on the profile and on the sign-up phone step.
 */
import { useId, useState } from "react"
import { Info } from "lucide-react"
import { pillStyles } from "@/components/ds/pill"
import { cn } from "@/lib/utils"

export const NOT_VERIFIED_WHY = "We can't text codes yet, so your number is saved but not verified. Your delivery partner will still see it."

export function NotVerifiedChip({ why = NOT_VERIFIED_WHY }: { why?: string }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  return (
    <>
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}
              className="group -my-2.5 inline-flex min-h-11 items-center rounded-full">
        <span className={cn(pillStyles({ tone: "warning", size: "sm" }), "gap-1 group-hover:brightness-95 group-aria-expanded:ring-1 group-aria-expanded:ring-warning/40")}>
          Not verified · SMS codes coming soon<Info className="size-3 opacity-70" aria-hidden /><span className="sr-only">: why?</span>
        </span>
      </button>
      <div id={id} hidden={!open} className="order-last basis-full">
        {open && <p className="mt-2 max-w-sm rounded-[14px] bg-surface px-3 py-2 type-caption text-ink-2">{why}</p>}
      </div>
    </>
  )
}

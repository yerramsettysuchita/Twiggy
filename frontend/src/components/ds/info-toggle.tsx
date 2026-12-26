"use client"
/**
 * InfoToggle: a small "i" button that shows a longer explanation in place. A disclosure (aria-expanded +
 * aria-controls), not a hover tooltip, so it works by touch, keyboard and screen reader alike. The panel takes the
 * full row, after the rest, when the parent is a flex-wrap or grid row.
 */
import { useId, useState } from "react"
import { Info } from "lucide-react"

export function InfoToggle({ label, children }: { label: string; children: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  return (
    <>
      <button type="button" aria-expanded={open} aria-controls={id} aria-label={label} onClick={() => setOpen(!open)}
              className="grid size-11 shrink-0 place-items-center rounded-full text-ink-2 hover:bg-surface aria-expanded:bg-surface aria-expanded:text-ink">
        <Info className="size-5" aria-hidden />
      </button>
      <div id={id} hidden={!open} className="order-last basis-full col-span-full">{open && children}</div>
    </>
  )
}

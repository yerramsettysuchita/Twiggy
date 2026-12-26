"use client"
/**
 * Sheet: a modal panel on Base UI Dialog (focus trap, Escape, focus return, aria-modal for free).
 * side="auto": a bottom sheet on phones, a floating side panel from 768 px. Opens on the spring curve
 * (--ease-spring, about 3 % overshoot), closes faster on an ease-in-out so dismissal feels immediate.
 */
import { Dialog } from "@base-ui/react/dialog"
import { X } from "lucide-react"
import { cn } from "@/lib/utils"
import { IconButton } from "./button"

export const Sheet = Dialog.Root
export const SheetTrigger = Dialog.Trigger
export const SheetClose = Dialog.Close

type Side = "auto" | "bottom" | "right"

const sides: Record<Side, string> = {
  bottom: "inset-x-0 bottom-0 max-h-[92dvh] rounded-t-sheet data-starting-style:translate-y-full data-ending-style:translate-y-full",
  right: "inset-y-3 right-3 w-[min(440px,calc(100vw-24px))] rounded-sheet data-starting-style:translate-x-[110%] data-ending-style:translate-x-[110%]",
  auto: [
    "inset-x-0 bottom-0 max-h-[92dvh] rounded-t-sheet data-starting-style:translate-y-full data-ending-style:translate-y-full",
    "md:inset-x-auto md:inset-y-3 md:right-3 md:bottom-3 md:max-h-none md:w-[440px] md:rounded-sheet",
    "md:data-starting-style:translate-x-[110%] md:data-starting-style:translate-y-0 md:data-ending-style:translate-x-[110%] md:data-ending-style:translate-y-0",
  ].join(" "),
}

export function SheetContent({ title, description, side = "auto", children, className, footer, ...props }:
  Omit<Dialog.Popup.Props, "title"> & { title: React.ReactNode; description?: React.ReactNode; side?: Side; footer?: React.ReactNode }) {
  return (
    <Dialog.Portal>
      <Dialog.Backdrop className="fixed inset-0 z-50 bg-black/25 transition-opacity duration-(--duration-base) data-starting-style:opacity-0 data-ending-style:opacity-0 supports-backdrop-filter:backdrop-blur-[2px]" />
      <Dialog.Popup data-slot="sheet" className={cn(
        "fixed z-50 flex flex-col bg-white shadow-(--shadow-float) outline-none",
        "transition-transform duration-(--duration-sheet) ease-(--ease-spring)",
        "data-ending-style:duration-(--duration-base) data-ending-style:ease-(--ease-in-out-soft)",
        sides[side], className)} {...props}>
        {side !== "right" && <div aria-hidden className="mx-auto mt-2 h-1.5 w-10 shrink-0 rounded-full bg-[#D1D1D6] md:hidden" />}
        <div className="flex items-start gap-3 px-fib3 pt-fib2 pb-fib1 md:pt-fib3">
          <div className="min-w-0 flex-1">
            <Dialog.Title className="type-section">{title}</Dialog.Title>
            {description && <Dialog.Description className="mt-1 type-subhead text-ink-2">{description}</Dialog.Description>}
          </div>
          <Dialog.Close render={<IconButton label="Close" size="sm" variant="secondary"><X /></IconButton>} />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-fib3 pb-fib3">{children}</div>
        {footer && <div className="border-t border-hairline px-fib3 py-fib2 pb-[max(13px,env(safe-area-inset-bottom))]">{footer}</div>}
      </Dialog.Popup>
    </Dialog.Portal>
  )
}

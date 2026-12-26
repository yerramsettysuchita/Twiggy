"use client"
/**
 * A horizontal rail. Card widths come from the rail's own width (container queries), so on a wide screen
 * exactly 2, 3 or 4 cards fit edge to edge with no half card at the end, and the same rail still works when
 * the Genie panel takes 38.2 % of the screen. The scrollbar is hidden; previous and next buttons scroll by one
 * page and are disabled at either end. On phones, cards are 78 % wide so the next one peeks in and invites a
 * swipe; the buttons are hidden there because touch scrolling is the natural gesture.
 */
import { useCallback, useEffect, useRef, useState } from "react"
import Link from "next/link"
import { ChevronLeft, ChevronRight } from "lucide-react"
import { cn } from "@/lib/utils"

export const RAIL_ITEM =
  "w-[78%] shrink-0 snap-start @lg:w-[calc((100%-21px)/2)] @3xl:w-[calc((100%-42px)/3)] @5xl:w-[calc((100%-63px)/4)]"

export function RailSection({ id, title, blurb, seeAllHref, children }: {
  id: string; title: string; blurb?: string; seeAllHref?: string; children: React.ReactNode
}) {
  const list = useRef<HTMLUListElement>(null)
  const [edge, setEdge] = useState({ start: true, end: false })

  const measure = useCallback(() => {
    const el = list.current
    if (!el) return
    setEdge({ start: el.scrollLeft <= 2, end: el.scrollLeft + el.clientWidth >= el.scrollWidth - 2 })
  }, [])

  useEffect(() => {
    const el = list.current
    if (!el) return
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(el)
    el.addEventListener("scroll", measure, { passive: true })
    return () => {
      ro.disconnect()
      el.removeEventListener("scroll", measure)
    }
  }, [measure, children])

  const page = (dir: 1 | -1) => {
    const el = list.current
    if (el) el.scrollBy({ left: dir * (el.clientWidth + 21), behavior: "smooth" })
  }
  const arrow = "hidden size-9 items-center justify-center rounded-full border bg-card shadow-card transition hover:border-ink-500 disabled:opacity-40 disabled:shadow-none md:inline-flex"

  return (
    <section aria-labelledby={id} className="@container space-y-fib2">
      <div className="flex items-end justify-between gap-2">
        <div className="min-w-0">
          <h2 id={id} className="type-section">{title}</h2>
          {blurb && <p className="type-subhead mt-1 text-ink-2">{blurb}</p>}
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {seeAllHref && <Link href={seeAllHref} className="mr-1 text-sm font-medium text-saffron-700 hover:underline">See all</Link>}
          <button type="button" className={arrow} onClick={() => page(-1)} disabled={edge.start} aria-label={`Previous: ${title}`}>
            <ChevronLeft className="size-5" aria-hidden />
          </button>
          <button type="button" className={arrow} onClick={() => page(1)} disabled={edge.end} aria-label={`Next: ${title}`}>
            <ChevronRight className="size-5" aria-hidden />
          </button>
        </div>
      </div>
      <ul ref={list} className={cn("relative flex snap-x snap-mandatory gap-fib3 overflow-x-auto pb-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden")}>
        {children}
      </ul>
    </section>
  )
}

/**
 * The home hero frame, shared by the real home page and its loading skeleton so the thali sits at exactly the same
 * place in both (no jump when the page takes over).
 * Desktop: two halves, the greeting and the search on the left, the turning thali (the one hero accent) on the right.
 * Phone (owner, 26 Dec): the thali shrinks to a small accent beside the greeting, so search, categories, moods and
 * the first restaurants all come within three screens. Areas and sizes: .home-hero in app/globals.css.
 */
import { cn } from "@/lib/utils"

export function HomeHeroLayout({ title, copy, art, className }: { title: React.ReactNode; copy: React.ReactNode; art: React.ReactNode; className?: string }) {
  return (
    <section className={cn("home-hero pt-fib3", className)}>
      <div className="min-w-0 self-center [grid-area:t] lg:self-end">{title}</div>
      <div className="min-w-0 space-y-fib3 [grid-area:c]">{copy}</div>
      {/* room above and below for the paper disc, which reaches 6% past the plate: never cut by the sticky header */}
      <div className="self-center [grid-area:a] lg:py-fib4">
        <HeroStage>{art}</HeroStage>
      </div>
    </section>
  )
}

/** A disc of warm paper (with its grain: a large art surface, no text on it) behind the plate. */
export function HeroStage({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative isolate mx-auto w-full max-w-[480px]">
      <div aria-hidden className="paper-grain absolute inset-[-6%] -z-10 rounded-full bg-surface" />
      {children}
    </div>
  )
}

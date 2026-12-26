/**
 * The layout of every entry screen: the onboarding questions, sign up / log in, the email code, the phone step, the
 * passport choice and the delivery address. One frame, so the whole way in reads as one flow and nothing jumps:
 *   - a header bar with the wordmark centred in it (16 px above it on a phone, 32 px on a desktop);
 *   - desktop (1024 px and up): one centred container, at most 1200 px, two columns centred against each other in
 *     the height left under the header: the promise on the left, the step card on the right, always 560 px wide;
 *   - phone: the step card first, then the promise below it (the card holds the step's h1 and its main button);
 *   - the meal scene only from 1280 px, about 420 px wide, straight on the paper (no panel around it);
 *   - a one-line footer (Privacy · Terms · Credits · © 2026 Twiggy); the full footer belongs to the signed-in pages.
 * The step card comes first in the page order on every width, so a screen reader meets the step's heading first.
 * A server-safe component (no hooks): pages and client components both use it.
 */
import Link from "next/link"
import { Check } from "lucide-react"
import { EatingScene } from "@/components/brand/eating-scene"
import { Wordmark } from "@/components/brand/logo"

const PROMISES = ["Allergens checked in code, not in a prompt", "Food + delivery + GST. No platform or surge fees", "Genie orders only after your yes"]
const FOOTER = [{ href: "/privacy", label: "Privacy" }, { href: "/terms", label: "Terms" }, { href: "/credits", label: "Credits" }]

export function EntryLayout({ children, below }: {
  children: React.ReactNode
  /** a line close under the card (e.g. "Already have an account? Log in") */
  below?: React.ReactNode
}) {
  return (
    <div className="flex min-h-dvh flex-col bg-paper">
      <header className="px-[21px] pt-4 lg:px-fib5 lg:pt-8 short:pt-4">
        <div className="mx-auto flex h-12 max-w-[1200px] items-center lg:h-14 short:h-12">
          <Link href="/" aria-label="Twiggy home" className="rounded-md"><Wordmark className="h-7 w-auto lg:h-9" title="Twiggy" /></Link>
        </div>
      </header>

      <main id="main" className="flex flex-1 px-[21px] pb-fib4 pt-fib2 lg:min-h-[calc(100dvh-88px)] lg:items-center lg:px-fib5 lg:py-fib4 short:min-h-[calc(100dvh-64px)] short:py-fib2">
        <div className="mx-auto grid w-full max-w-[1200px] grid-cols-[minmax(0,1fr)] gap-fib5 lg:grid-cols-[minmax(0,1fr)_560px] lg:items-center lg:gap-fib6">
          {/* the step: first in the page order; right-hand column on a desktop */}
          <div className="mx-auto w-full min-w-0 max-w-[560px] lg:col-start-2 lg:row-start-1">
            <div data-entry-card className="rounded-[28px] lg:bg-white lg:p-fib4 lg:shadow-float short:px-fib4 short:py-fib3">{children}</div>
            {below && <div className="mt-4 text-center type-subhead text-ink-2">{below}</div>}
          </div>

          {/* the promise: under the step on a phone, the left-hand column on a desktop */}
          <section aria-label="What Twiggy promises" className="mx-auto w-full max-w-[560px] lg:col-start-1 lg:row-start-1 lg:mx-0 lg:max-w-[520px]">
            <p className="type-section text-balance lg:type-title xl:text-[3rem] xl:leading-[1.08]">Food that is safe for you, with an honest bill.</p>
            <p className="mt-fib2 type-body text-ink-2 lg:mt-6">Tell us three things. Every menu is then checked against them, and Genie can never add a dish that breaks them.</p>
            <ul className="mt-fib3 space-y-2 type-subhead text-ink-2 lg:mt-8">
              {PROMISES.map((t) => <li key={t} className="flex items-start gap-2"><Check className="mt-0.5 size-4 shrink-0 text-veg" aria-hidden />{t}</li>)}
            </ul>
            {/* comic identity: the meal scene, only where there is room for it; decoration, never behind text */}
            <EatingScene bare sizes="420px" className="mt-12 hidden h-auto w-full max-w-[420px] xl:block" />
          </section>
        </div>
      </main>

      <footer className="px-[21px] pb-fib3 pt-fib2 lg:px-fib5">
        <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-center gap-x-2 gap-y-1 type-caption text-ink-2 lg:justify-start">
          <nav aria-label="Footer" className="inline-flex items-center gap-x-2">
            {FOOTER.map((l, i) => [
              i > 0 && <span key={`dot-${l.href}`} aria-hidden>·</span>,
              <Link key={l.href} href={l.href} className="inline-flex min-h-6 items-center font-medium text-ink-2 underline-offset-4 hover:text-ink hover:underline">{l.label}</Link>,
            ])}
          </nav>
          <span aria-hidden>·</span>
          <span>© 2026 Twiggy</span>
        </div>
      </footer>
    </div>
  )
}

/** The step heading inside the card: one h1 per page (the big headline beside it is decoration, a <p>). */
export function EntryTitle({ title, lead }: { title: string; lead?: React.ReactNode }) {
  return (
    <div className="mb-fib3 space-y-1 short:mb-fib2">
      <h1 className="type-section">{title}</h1>
      {lead && <p className="type-subhead text-ink-2">{lead}</p>}
    </div>
  )
}

export const entryLink = "font-semibold text-accent-600 underline-offset-2 hover:underline"

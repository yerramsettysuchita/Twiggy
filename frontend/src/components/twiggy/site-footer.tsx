/**
 * The footer of every page, signed in or not: the brand and its promise, then Company, Developers and Legal links.
 * Credits sits under Legal: the photo licences ask for visible attribution, and the owner-generated art is listed there.
 * A plain hairline opens it: the comic drawings stay in empty states, onboarding and the home hero (owner, 26 Dec).
 * A server component: links only, no JS.
 */
import Link from "next/link"
import { Wordmark } from "@/components/brand/logo"
import { cn, PAGE } from "@/lib/utils"

const COLUMNS: { title: string; links: { href: string; label: string }[] }[] = [
  { title: "Company", links: [{ href: "/about", label: "About" }, { href: "/different", label: "Why Twiggy" }, { href: "/roadmap", label: "Roadmap" },
                              { href: "/roadmap#partners", label: "Partner with us" }, { href: "/about#get-app", label: "Get the app" }] },
  { title: "Developers", links: [{ href: "/developers", label: "Developers (MCP)" }, { href: "/evals", label: "Eval dashboard" }] },
  { title: "Legal", links: [{ href: "/privacy", label: "Privacy" }, { href: "/terms", label: "Terms" }, { href: "/credits", label: "Credits" }] },
]

export function SiteFooter({ className }: { className?: string }) {
  return (
    <footer className={cn("mt-fib5 border-t border-hairline bg-surface", className)}>
      <div className={cn(PAGE, "grid gap-fib4 py-fib4 md:grid-cols-12 md:py-fib5")}>
        <div className="space-y-fib2 md:col-span-5">
          <Wordmark className="h-7 w-auto" title="Twiggy" />
          <p className="max-w-sm type-subhead text-ink-2">Honest food ordering for the AI era. The bill you approve is the bill you pay; your diet and allergies are enforced by the server; Genie never orders without your yes.</p>
        </div>
        <nav aria-label="Footer" className="grid grid-cols-2 gap-fib3 sm:grid-cols-3 md:col-span-7">
          {COLUMNS.map((c) => (
            <div key={c.title}>
              <h2 className="mb-2 type-caption font-semibold uppercase tracking-[0.06em] text-ink-2">{c.title}</h2>
              <ul className="space-y-2">
                {c.links.map((l) => (
                  <li key={l.href}><Link href={l.href} className="type-subhead font-medium text-ink underline-offset-4 hover:underline">{l.label}</Link></li>
                ))}
              </ul>
            </div>
          ))}
        </nav>
        <p className="border-t border-hairline pt-fib3 type-caption text-ink-2 md:col-span-12">© 2026 Twiggy</p>
      </div>
    </footer>
  )
}

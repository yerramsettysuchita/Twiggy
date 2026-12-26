/**
 * The frame for signed-out visitors: the public header (logo, For developers / MCP, Partner with us, Get the app,
 * Log in, Sign up), the page, the full footer. Used by the information pages when nobody is signed in. Links only: no session, cart or Genie here.
 */
import Link from "next/link"
import { Wordmark } from "@/components/brand/logo"
import { cn, PAGE } from "@/lib/utils"
import { SiteFooter } from "./site-footer"

const LINKS = [
  { href: "/developers", label: "For developers / MCP" },
  { href: "/roadmap#partners", label: "Partner with us" },
  { href: "/about#get-app", label: "Get the app" },
]

export function PublicHeader() {
  const link = "rounded-full px-3 py-2 text-[15px] font-medium text-ink transition-colors duration-(--duration-fast) hover:bg-surface"
  const pill = "inline-flex h-10 items-center rounded-full px-4 text-[15px] font-semibold transition-colors duration-(--duration-fast) lg:h-11 lg:px-5"
  return (
    <header className="relative z-30 bg-white">
      <div className={cn(PAGE, "flex h-(--header-h) items-center gap-2 lg:gap-fib3")}>
        <a href="#main" className="sr-only focus:not-sr-only">Skip to content</a>
        <Link href="/" aria-label="Twiggy home" className="shrink-0 rounded-md"><Wordmark className="h-7 w-auto lg:h-9" title="Twiggy" /></Link>
        <nav aria-label="Site" className="ml-auto hidden items-center gap-1 md:flex">
          {LINKS.map((l) => <Link key={l.href} href={l.href} className={link}>{l.label}</Link>)}
        </nav>
        <div className="ml-auto flex items-center gap-2 md:ml-fib2">
          <Link href="/login" className={cn(pill, "text-ink hover:bg-surface")}>Log in</Link>
          <Link href="/" className={cn(pill, "bg-accent-600 text-white shadow-button hover:bg-accent-700")}>Sign up</Link>
        </div>
      </div>
    </header>
  )
}

export function PublicFrame({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <PublicHeader />
      <main id="main" className="flex-1">{children}</main>
      <SiteFooter />
    </div>
  )
}

"use client"
/**
 * The frame around every page: header (delivery address, then Search, Genie, Cart, Alerts and the profile menu), the 61.8 / 38.2 storefront and Genie
 * split on desktop, a full-screen Genie and a bottom navigation on mobile, and the sticky cart bar.
 * Every store page needs a ready account (lib/access.ts decides, this applies it). Signed out, "/" is the onboarding
 * questions and the information pages get the public header; any other page goes to log in and comes back after.
 * A new account passes sign up, the email code and its delivery address on the way.
 */
import { useEffect, useState } from "react"
import Link from "next/link"
import { usePathname, useRouter } from "next/navigation"
import { Bell, ChevronDown, ChevronRight, Home, Search, ShoppingBag, Sparkles, User } from "lucide-react"
import { Button } from "@/components/ui/button"
import { useCart } from "@/lib/cart"
import { prefetchOrder } from "@/lib/order-prefetch"
import { redirectFor, routeKind } from "@/lib/access"
import { useSession } from "@/lib/session"
import { useUi } from "@/lib/ui-state"
import { cn, PAGE, rupees } from "@/lib/utils"
import { Wordmark } from "@/components/brand/logo"
import { HeroThali } from "./hero/hero-thali"
import { HomeHeroLayout } from "./home-hero"
import { AddressPicker } from "./address-picker"
import { CartSheet } from "./cart-sheet"
import { GeniePanel } from "./genie-panel"
import { LiveOrderPill, useLiveOrder } from "./live-order-pill"
import { useUnread } from "./notify-bits"
import { ProfileMenu } from "./profile-menu"
import { PublicFrame } from "./public-frame"
import { SiteFooter } from "./site-footer"

export function AppShell({ children }: { children: React.ReactNode }) {
  const path = usePathname()
  const router = useRouter()
  const { stage, loading } = useSession()
  const kind = routeKind(path)
  // the tracking page's order request starts now, beside GET /api/me, not after it (lib/order-prefetch.ts)
  useEffect(() => prefetchOrder(path), [path])

  // where this session belongs, once the profile is known (the query is read only on the client: loading is
  // true on the server, so the server never needs it)
  const target = loading ? null
    : redirectFor(stage, path, path + window.location.search, new URLSearchParams(window.location.search))
  useEffect(() => { if (target) router.replace(target) }, [target, router])

  if (target) return <ShellSkeleton />
  if (kind === "app") return loading ? <ShellSkeleton /> : <Shell>{children}</Shell>
  if (stage === "ready" && (kind === "landing" || kind === "info" || kind === "unknown")) return <Shell>{children}</Shell>
  if (kind === "info") return <PublicFrame>{children}</PublicFrame>
  // the group room: the full app frame for a ready account (the host needs the cart sheet), the public one for a
  // member who opened the link without an account
  if (kind === "group") return loading ? <ShellSkeleton /> : stage === "ready" ? <Shell>{children}</Shell> : <PublicFrame>{children}</PublicFrame>
  // "/" while loading or signed out (its page shows the landing or the home skeleton), sign-in steps, open pages, 404
  return <>{children}</>
}

/** The signed-in frame: header, storefront (and the Genie split), footer, cart bar, bottom nav and sheets. */
function Shell({ children }: { children: React.ReactNode }) {
  const { genieOpen, setGenieOpen } = useUi()
  return (
    <div className="flex min-h-dvh flex-col">
      <Header />
      <div className="flex flex-1">
        <main id="main" className={cn("min-w-0 flex-1 pb-28 lg:pb-fib4", genieOpen && "split-main")}>
          {/* at least one screen tall: the footer never starts in view while a page is still loading, so the page
              arriving cannot push it down (that shift was 0.36 CLS on the tracking page) */}
          <div className="min-h-[calc(100dvh-var(--header-h))]">{children}</div>
          <SiteFooter />
        </main>
        {genieOpen && (
          <aside className="split-genie fixed inset-0 z-40 lg:sticky lg:top-(--header-h) lg:z-0 lg:h-[calc(100dvh-var(--header-h))] lg:border-l">
            <GeniePanel onClose={() => setGenieOpen(false)} />
          </aside>
        )}
      </div>
      <CartBar />
      <BottomNav />
      <CartSheet />
      <AddressPicker />
    </div>
  )
}

function Header() {
  const { profile } = useSession()
  const { cart, setOpen } = useCart()
  const { genieOpen, setGenieOpen, setAddressOpen } = useUi()
  const path = usePathname()
  const count = cart?.items.reduce((n, i) => n + i.quantity, 0) ?? 0
  const unread = useUnread()
  const scrolled = useScrolled()
  const badge = "num absolute -right-1.5 -top-2 min-w-[18px] rounded-full bg-accent-600 px-1 text-center text-[11px] font-semibold leading-[18px] text-white"
  // every item: one height, one padding, one 20px icon, one line of 15px text (never wraps), so the row reads evenly
  const nav = "relative inline-flex h-11 shrink-0 items-center gap-2 whitespace-nowrap rounded-full px-3 text-[15px] font-medium leading-none text-ink transition-colors duration-(--duration-fast) hover:bg-surface aria-[current=page]:text-accent-700 aria-pressed:bg-ink aria-pressed:text-white aria-expanded:bg-surface"
  const home = profile?.addresses?.find((a) => a.id === profile.default_address_id)
  const where = home ? (home.label === "home" ? "Home" : home.label === "work" ? "Work" : "Other") : profile?.city
  // the area, not the flat number: "Kasturba Road, Bengaluru"
  const area = home ? [home.street || home.landmark, home.city].filter(Boolean).join(", ") : profile?.address
  return (
    // translucent warm glass and a soft shadow once the page scrolls under it; a plain paper bar at the top
    <header data-scrolled={scrolled || undefined}
            className="ink-icons sticky top-0 z-30 bg-paper transition-[background-color,box-shadow] duration-(--duration-base) data-scrolled:glass data-scrolled:shadow-[0_1px_0_rgba(0,0,0,0.05),0_8px_24px_-12px_rgba(0,0,0,0.14)]">
     <div className={cn(PAGE, "flex h-(--header-h) items-center gap-2 sm:gap-3 lg:gap-fib3")}>
      <a href="#main" className="sr-only focus:not-sr-only">Skip to content</a>
      <Link href="/" aria-label="Twiggy home" className="shrink-0 rounded-md"><Wordmark className="h-7 w-auto lg:h-8" title="Twiggy" /></Link>
      {/* One line: the bold label, the area (cut with an ellipsis when long), a chevron. The delivery time is on
          every restaurant card and in the cart, not here. No aria-label: the name is the visible text plus a hidden
          ", change delivery address", so it starts with what a voice-control user sees and says (WCAG 2.5.3). */}
      <button onClick={() => setAddressOpen(true)}
              className="flex h-11 min-w-0 max-w-[26rem] items-center gap-2 rounded-full px-2.5 text-left transition hover:bg-surface lg:px-3">
        <span className="shrink-0 whitespace-nowrap text-[15px] font-bold leading-none lg:text-base">{where}<span className="sr-only">,</span></span>
        <span className="min-w-0 truncate text-[15px] leading-none text-ink-2">{area}</span>
        <span className="sr-only">, change delivery address</span>
        <ChevronDown className="size-4 shrink-0 text-accent-600" aria-hidden />
      </button>

      {/* phones and tablets: a compact icon row (phones also have the bottom navigation) */}
      <div className="ml-auto flex shrink-0 items-center gap-1 lg:hidden">
        <Button variant="ghost" size="icon" className="hidden rounded-full sm:inline-flex" aria-label="Search" nativeButton={false} render={<Link href="/restaurants" />}>
          <Search className="size-5" />
        </Button>
        <Button variant="ghost" size="icon" className="hidden rounded-full sm:inline-flex" onClick={() => setGenieOpen(!genieOpen)} aria-pressed={genieOpen} aria-label="Genie">
          <Sparkles className="size-5" />
        </Button>
        <Button variant="ghost" size="icon" className="relative hidden rounded-full sm:inline-flex" aria-label={`Cart, ${count} item${count === 1 ? "" : "s"}`} onClick={() => setOpen(true)}>
          <ShoppingBag className="size-5" />
          {count > 0 && <span className={cn(badge, "-right-0.5 -top-0.5")}>{count}</span>}
        </Button>
        <Button variant="ghost" size="icon" className="relative rounded-full" aria-label={`Alerts, ${unread} unread`} nativeButton={false} render={<Link href="/notifications" />}>
          <Bell className="size-5" />
          {unread > 0 && <span className={cn(badge, "-right-0.5 -top-0.5")}>{unread}</span>}
        </Button>
        <ProfileMenu itemClass={nav} compact />
      </div>

      {/* desktop: at most five labelled items, evenly spaced */}
      <nav aria-label="Main" className="ml-auto hidden shrink-0 items-center gap-1 lg:flex xl:gap-2">
        <Link href="/restaurants" className={nav} aria-current={path.startsWith("/restaurants") || path.startsWith("/category") ? "page" : undefined}>
          <Search className="size-5" aria-hidden />Search
        </Link>
        <button className={nav} onClick={() => setGenieOpen(!genieOpen)} aria-pressed={genieOpen}>
          <Sparkles className="size-5" aria-hidden />Genie
        </button>
        <button className={nav} onClick={() => setOpen(true)} aria-label={`Cart, ${count} item${count === 1 ? "" : "s"}`}>
          <span className="relative"><ShoppingBag className="size-5" aria-hidden />{count > 0 && <span className={badge}>{count}</span>}</span>Cart
        </button>
        <Link href="/notifications" className={nav} aria-label={`Alerts, ${unread} unread`} aria-current={path === "/notifications" ? "page" : undefined}>
          <span className="relative"><Bell className="size-5" aria-hidden />{unread > 0 && <span className={badge}>{unread}</span>}</span>Alerts
        </Link>
        <ProfileMenu itemClass={nav} />
      </nav>
     </div>
    </header>
  )
}

/** True once the page has scrolled a little (the header turns to glass). */
function useScrolled() {
  const [scrolled, setScrolled] = useState(false)
  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 4)
    on()
    window.addEventListener("scroll", on, { passive: true })
    return () => window.removeEventListener("scroll", on)
  }, [])
  return scrolled
}

/**
 * The cart bar, above the bottom nav while the cart has items. It springs up from below when it first appears
 * (CSS @starting-style in globals.css: no JS, instant with reduced motion) and the item count pops on every
 * change, instead of the whole bar re-mounting. The single accent colour: green stays for diet and safety only.
 */
function CartBar() {
  const { cart, setOpen, pulse } = useCart()
  const { genieOpen } = useUi()
  const live = useLiveOrder()  // Batch G: the live order pill sits above the cart bar
  const onCartPage = usePathname() === "/cart"  // the page has its own pay button
  const hasCart = !!cart?.items.length && !onCartPage
  if ((!hasCart && !live) || genieOpen) return null
  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-16 z-30 space-y-2 px-[13px] pb-2 sm:bottom-0 sm:pb-[21px] lg:left-auto lg:right-[34px] lg:w-[400px] lg:px-0">
      {live && <LiveOrderPill order={live} />}
      {hasCart && (
        <CartBarView count={cart.items.reduce((n, i) => n + i.quantity, 0)} total={cart.bill?.total ?? 0}
                     restaurant={cart.restaurant_name ?? ""} billed={!!cart.bill} pulse={pulse} onOpen={() => setOpen(true)} />
      )}
    </div>
  )
}

/** The bar itself, without the cart context (also rendered on /design). */
export function CartBarView({ count, total, restaurant, billed, pulse = 0, onOpen, className }: {
  count: number; total: number; restaurant: string; billed: boolean; pulse?: number; onOpen?: () => void; className?: string
}) {
  return (
    <button onClick={onOpen}
            className={cn("cart-bar pointer-events-auto flex h-[60px] w-full items-center gap-3 rounded-[20px] bg-accent-600 pl-[13px] pr-[16px] text-left text-white shadow-(--shadow-float) hover:bg-accent-700 active:scale-[0.98]", className)}>
      <span key={pulse} aria-hidden className="num grid size-9 shrink-0 animate-pop place-items-center rounded-full bg-white/20 text-base font-semibold">{count}</span>
      <span className="min-w-0 flex-1">
        <span className="num block text-[15px] font-semibold leading-tight">{count} item{count > 1 ? "s" : ""} · {rupees(total)}</span>
        <span className="block truncate text-xs leading-tight">from {restaurant}{billed ? ", all charges included" : ""}</span>
      </span>
      <span className="flex shrink-0 items-center gap-0.5 text-[15px] font-semibold">View cart <ChevronRight className="size-4" aria-hidden /></span>
    </button>
  )
}

// the active tab gets a soft pill behind its icon that springs in (instant with reduced motion)
function NavIcon({ active, children }: { active: boolean; children: React.ReactNode }) {
  return (
    <span className="relative flex h-7 w-14 items-center justify-center">
      <span aria-hidden className={cn("absolute inset-0 rounded-[58%_42%_55%_45%/60%_48%_52%_40%] bg-turmeric/30 transition-[transform,opacity] duration-(--duration-sheet) ease-(--ease-spring)",
                                      active ? "scale-100 opacity-100" : "scale-50 opacity-0")} />
      <span className="relative">{children}</span>
    </span>
  )
}

function BottomNav() {
  const path = usePathname()
  const { genieOpen, setGenieOpen } = useUi()
  const { setOpen, cart } = useCart()
  const count = cart?.items.reduce((n, i) => n + i.quantity, 0) ?? 0
  const item = "group relative flex flex-1 flex-col items-center justify-center gap-0.5 text-[11px] font-medium text-ink-2 transition-colors duration-(--duration-fast)"
  const on = "text-accent-700"
  const home = path === "/" && !genieOpen
  const search = path.startsWith("/restaurants") && !genieOpen
  const profile = path === "/profile" && !genieOpen
  return (
    <nav aria-label="Main" className="ink-icons glass fixed inset-x-0 bottom-0 z-30 flex h-16 shadow-[0_-1px_0_rgba(0,0,0,0.06)] pb-[env(safe-area-inset-bottom)] sm:hidden">
      <Link href="/" className={cn(item, home && on)} aria-current={home ? "page" : undefined} onClick={() => setGenieOpen(false)}><NavIcon active={home}><Home className="size-5" aria-hidden /></NavIcon>Home</Link>
      <Link href="/restaurants" className={cn(item, search && on)} aria-current={search ? "page" : undefined} onClick={() => setGenieOpen(false)}><NavIcon active={search}><Search className="size-5" aria-hidden /></NavIcon>Search</Link>
      <button className={cn(item, genieOpen && on)} onClick={() => setGenieOpen(!genieOpen)} aria-pressed={genieOpen}><NavIcon active={genieOpen}><Sparkles className="size-5" aria-hidden /></NavIcon>Genie</button>
      <button className={cn(item)} onClick={() => setOpen(true)} aria-label={`Cart, ${count} items`}>
        <NavIcon active={false}><ShoppingBag className="size-5" aria-hidden /></NavIcon>Cart
        {count > 0 && <span className="num absolute right-[24%] top-1 min-w-[16px] rounded-full bg-accent-600 px-1 text-center text-[10px] leading-4 text-white">{count}</span>}
      </button>
      <Link href="/profile" className={cn(item, profile && on)} aria-current={profile ? "page" : undefined} onClick={() => setGenieOpen(false)}><NavIcon active={profile}><User className="size-5" aria-hidden /></NavIcon>Profile</Link>
    </nav>
  )
}

/** `home`: the loading screen of "/" (passed in, not read here: this is also a Suspense fallback on dynamic routes). */
export function ShellSkeleton({ home = false }: { home?: boolean }) {
  const bar = "skeleton-shimmer rounded-full"
  return (
    <div className="flex min-h-dvh flex-col" aria-busy="true" aria-label="Loading">
      <div className="h-(--header-h)" />
      {home && (
        // shown only to a returning visitor (html.tw-session, set before first paint): the hero thali paints at
        // once in the same place the home page puts it
        <div className={cn(PAGE, "hidden [.tw-session_&]:block")}>
          <HomeHeroLayout
            title={<div className="space-y-3"><div className={cn(bar, "h-9 w-11/12 lg:h-12")} /><div className={cn(bar, "h-9 w-2/3 lg:h-12")} /></div>}
            copy={<>
              <div className={cn(bar, "h-14 w-full lg:h-16")} />
              <div className={cn(bar, "h-8 w-56")} />
            </>}
            art={<HeroThali />}
          />
        </div>
      )}
      <div className={cn(PAGE, "space-y-fib2 py-fib3", home && "[.tw-session_&]:hidden")}>
        <div className={cn(bar, "h-10 w-2/3")} />
        <div className="grid gap-fib2 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }, (_, i) => <div key={i} className="skeleton-shimmer aspect-[4/3] rounded-[20px]" />)}
        </div>
      </div>
    </div>
  )
}

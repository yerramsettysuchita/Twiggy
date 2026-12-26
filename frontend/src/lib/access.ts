/**
 * Which pages need an account, and where each session stage goes. Plain functions (no React), so the rules sit in
 * one place: AppShell applies them on every navigation. The server holds the same line on its own (every commerce,
 * cart, order, Genie and notification endpoint answers 401 without a user), so a page that slipped through would
 * still show nothing.
 */
import type { Stage } from "./session"

export type RouteKind =
  | "landing"    // "/": the 3 onboarding questions when signed out, Home when ready
  | "auth"       // sign up, log in, the magic link: only while signed out
  | "verify"     // the email code, right after sign up
  | "phone"      // add a mobile number (older accounts, at their next login)
  | "onboarding" // the questions for a signed-in account that has no passport yet
  | "passport"   // "keep my saved passport" or "use these new answers", after a log in
  | "location"   // the delivery address: the first time inside the account, and later to add or edit one
  | "info"       // public information pages: About, What makes Twiggy different, Developers, Evals, Roadmap, Credits, Privacy, Terms
  | "group"      // a group order room (/group/<code>): members join by link without an account
  | "open"       // password reset, offline page, dev mailbox, design tools: no gate either way
  | "app"        // everything else Twiggy serves: needs a ready account
  | "unknown"    // no such page: the 404, public

const AUTH = new Set(["/login", "/login/magic", "/signup"])
const INFO = new Set(["/about", "/different", "/developers", "/evals", "/roadmap", "/credits", "/privacy", "/terms"])
const OPEN = new Set(["/reset", "/offline", "/dev/mailbox", "/design"])
/** The app's own pages. Any other path is the 404 page. */
const APP = /^\/(restaurants(\/[^/]+)?|category\/[^/]+|orders\/[^/]+|profile|notifications|cart)\/?$/

export function routeKind(path: string): RouteKind {
  if (path === "/") return "landing"
  if (AUTH.has(path)) return "auth"
  if (path === "/verify") return "verify"
  if (path === "/phone") return "phone"
  if (path === "/onboarding") return "onboarding"
  if (path === "/passport") return "passport"
  if (path === "/location") return "location"
  if (/^\/group\/[A-Za-z0-9_-]{6,24}\/?$/.test(path)) return "group"
  if (INFO.has(path)) return "info"
  if (OPEN.has(path)) return "open"
  if (APP.test(path)) return "app"
  return "unknown"
}

const STEPS = new Set<RouteKind>(["auth", "verify", "phone", "onboarding", "passport", "location"])

/**
 * The page to return to after signing in. Only a path on this site (never "//evil.example" or "https://..."),
 * and never a sign-in step itself, so a crafted link cannot send anyone elsewhere or into a loop.
 */
export function safeNext(raw: string | null | undefined): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.includes("\\")) return "/"
  try {
    const u = new URL(raw, "https://twiggy.invalid")
    if (u.origin !== "https://twiggy.invalid") return "/"
    if (STEPS.has(routeKind(u.pathname))) return "/"
    return u.pathname + u.search + u.hash
  } catch {
    return "/"
  }
}

/** The return page from a URL's query (`next`), checked by safeNext. */
export function nextFrom(params: URLSearchParams): string {
  return safeNext(params.get("next"))
}

export const withNext = (page: string, next: string) => (next === "/" ? page : `${page}?next=${encodeURIComponent(next)}`)

/** The screen a stage belongs on, on the way to `target`. */
export function stepFor(stage: Stage, target: string): string {
  switch (stage) {
    case "anon": return withNext("/login", target)
    case "verify": return withNext("/verify", target)
    case "phone": return withNext("/phone", target)
    case "onboard": return withNext("/onboarding", target)
    case "conflict": return withNext("/passport", target)
    case "locate": return withNext("/location", target)
    case "ready": return target
  }
}

/**
 * Where to send this session from this page, or null to stay.
 * `here` is the current path with its query; `params` its query.
 */
export function redirectFor(stage: Stage, path: string, here: string, params: URLSearchParams): string | null {
  const kind = routeKind(path)
  const go = (to: string) => (to === here ? null : to)
  const own = (step: Stage) => (stage === step ? null : go(stepFor(stage, nextFrom(params))))
  switch (kind) {
    case "app": return stage === "ready" ? null : go(stepFor(stage, here))
    case "landing": return stage === "anon" || stage === "ready" ? null : go(stepFor(stage, "/"))
    case "auth": return own("anon")
    case "verify": return own("verify")
    // the missing number at the next login, and later "Change" from the profile
    case "phone": return stage === "phone" || stage === "ready" ? null : go(stepFor(stage, nextFrom(params)))
    case "onboarding": return own("onboard")
    case "passport": return own("conflict")
    // the first address, and later "add / edit an address" from the profile or the header
    case "location": return stage === "locate" || stage === "ready" ? null : go(stepFor(stage, nextFrom(params)))
    default: return null
  }
}

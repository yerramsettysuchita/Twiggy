// Access rules in a real browser (the frontend half; backend/tests/test_auth_first.py is the API half):
//   1. signed out, every protected page (and every in-account step) goes to /login?next=<that page>; every public
//      page stays public, with no "guest" or "demo" wording; "/" is the 3 onboarding questions
//   2. signing in (the sample account) returns to the page that asked, query string included
//   3. a crafted ?next= can never leave the site
//   4. a new account half way (not verified, not onboarded, no address) is held at its step on every protected page
//   5. the session survives a reload; log out clears it and returns to the first page
//   node scripts/access-live.mjs [http://localhost:3000] [http://localhost:8000]
import { chromium } from "playwright-core"
import { addressStep, assertCleanCopy, freshEmail, freshPhone, mailboxCode, PASSWORD } from "./lib/account.mjs"

const BASE = process.argv[2] || "http://localhost:3000"
const API = process.argv[3] || "http://localhost:8000"
const browser = await chromium.launch({ channel: "chrome" })
let fails = 0
const log = (ok, name, detail = "") => {
  if (!ok) fails++
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  (" + detail + ")" : ""}`)
}
const path = (page) => { const u = new URL(page.url()); return u.pathname + u.search }

// every protected route the app serves (a group room, /group/<code>, opens to anyone with the link: group-live.mjs checks it)
const PROTECTED = ["/restaurants", "/restaurants?q=paneer", "/restaurants/R001", "/orders/TW-ANY", "/profile", "/notifications"]
const STEPS = ["/verify", "/onboarding", "/passport", "/location"] // in-account steps: signed out they ask for a log in
const PUBLIC = ["/", "/login", "/signup", "/reset", "/different", "/developers", "/evals", "/roadmap", "/credits", "/privacy", "/terms", "/about", "/no-such-page"]

// 1. signed out
let ctx = await browser.newContext({ viewport: { width: 390, height: 844 } })
let page = await ctx.newPage()
for (const p of PROTECTED) {
  await page.goto(BASE + p)
  await page.waitForURL(/\/login/, { timeout: 8000 }).catch(() => {})
  const want = `/login?next=${encodeURIComponent(p)}`
  log(path(page) === want, `signed out: ${p} goes to log in`, path(page))
}
for (const p of STEPS) {
  await page.goto(BASE + p)
  await page.waitForURL(/\/login/, { timeout: 8000 }).catch(() => {})
  log(path(page) === "/login", `signed out: ${p} asks for a log in`, path(page))
}
for (const p of PUBLIC) {
  await page.goto(BASE + p, { waitUntil: "networkidle" })
  log(new URL(page.url()).pathname === p, `signed out: ${p} stays public`, path(page))
  let clean = true
  try { await assertCleanCopy(page, p) } catch (e) { clean = false; console.log("   ", e.message) }
  log(clean, `signed out: ${p} has no guest or demo wording`)
}
await page.goto(BASE + "/", { waitUntil: "networkidle" })
log(await page.getByRole("heading", { name: "I eat" }).count() === 1 && await page.getByRole("button", { name: "Vegetarian", exact: true }).count() === 1,
    "signed out: / is the onboarding (diet first)")
log(await page.getByRole("link", { name: "Log in" }).count() >= 1, "signed out: / offers log in for existing users")
await ctx.close()

// 2. sign in returns to the page that asked
ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
page = await ctx.newPage()
await page.goto(BASE + "/restaurants?q=paneer")
await page.waitForURL(/\/login/)
await page.getByRole("button", { name: "Log in with the sample account" }).click()
await page.waitForURL((u) => u.pathname === "/restaurants")
log(path(page) === "/restaurants?q=paneer", "after sign in: back to the original page with its query", path(page))
// 5. reload keeps the session
await page.reload()
await page.waitForLoadState("networkidle")
log(path(page) === "/restaurants?q=paneer", "session survives a reload", path(page))
await page.goto(BASE + "/login")
await page.waitForURL((u) => u.pathname !== "/login")
log(new URL(page.url()).pathname === "/", "signed in: /login moves on to the store", path(page))
await page.goto(BASE + "/profile")
await page.getByRole("button", { name: "Log out" }).click()
await page.getByRole("button", { name: "Vegetarian", exact: true }).waitFor()
log(new URL(page.url()).pathname === "/", "log out returns to the first page (the onboarding)", path(page))
await page.goto(BASE + "/profile")
await page.waitForURL(/\/login/)
log(path(page) === "/login?next=%2Fprofile", "after log out the store is closed again", path(page))
await ctx.close()

// 3. crafted next values
for (const bad of ["//evil.example/x", "https://evil.example/", "/\\evil.example", "/verify", "javascript:alert(1)"]) {
  ctx = await browser.newContext()
  page = await ctx.newPage()
  await page.goto(`${BASE}/login?next=${encodeURIComponent(bad)}`)
  await page.getByRole("button", { name: "Log in with the sample account" }).click()
  await page.waitForURL((u) => u.pathname !== "/login", { timeout: 8000 }).catch(() => {})
  const u = new URL(page.url())
  log(u.origin === new URL(BASE).origin && u.pathname === "/", `next=${bad} lands on the home page`, page.url())
  await ctx.close()
}

// 4. a half-finished account is held at its step
ctx = await browser.newContext()
page = await ctx.newPage()
const email = freshEmail("access")
await page.goto(BASE + "/signup?next=%2Fnotifications")
await page.getByLabel("Name").fill("Access Check")
await page.getByLabel("Email").fill(email)
await page.getByLabel("Password").fill(PASSWORD)
await page.getByLabel("Mobile number").fill(freshPhone())
await page.getByRole("button", { name: "Create account" }).click()
await page.waitForURL(/\/verify/)
log(path(page) === "/verify?next=%2Fnotifications", "sign up keeps the return page", path(page))
for (const p of ["/", "/restaurants", "/profile"]) {
  await page.goto(BASE + p)
  await page.waitForURL(/\/verify/, { timeout: 8000 }).catch(() => {})
  log(new URL(page.url()).pathname === "/verify", `not verified: ${p} holds at the code screen`, path(page))
}
await page.goto(BASE + "/verify?next=%2Fnotifications")
await page.getByLabel("6 digit code").fill(await mailboxCode(API, email))
await page.getByRole("button", { name: "Verify email" }).click()
await page.waitForURL(/\/onboarding/) // signed up on /signup directly: no answers were held, so the questions now
for (const p of ["/restaurants/R001", "/verify"]) {
  await page.goto(BASE + p)
  await page.waitForURL(/\/onboarding/, { timeout: 8000 }).catch(() => {})
  log(new URL(page.url()).pathname === "/onboarding", `not onboarded: ${p} holds at onboarding`, path(page))
}
await page.goto(BASE + "/onboarding?next=%2Fnotifications")
await page.getByRole("button", { name: "Show me safe food" }).click()
await page.waitForURL(/\/location/)
log(path(page) === "/location?next=%2Fnotifications", "onboarding done: on to the delivery address, keeping the return page", path(page))
for (const p of ["/restaurants", "/profile"]) {
  await page.goto(BASE + p)
  await page.waitForURL(/\/location/, { timeout: 8000 }).catch(() => {})
  log(new URL(page.url()).pathname === "/location", `no address yet: ${p} holds at the address step`, path(page))
}
await page.goto(BASE + "/location?next=%2Fnotifications")
await addressStep(page, { how: "search", city: "Bengaluru" })
log(new URL(page.url()).pathname === "/notifications", "address saved: on to the page first asked for (/notifications)", path(page))
await ctx.close()

await browser.close()
console.log(fails ? `${fails} FAILED` : "all passed")
process.exit(fails ? 1 : 0)

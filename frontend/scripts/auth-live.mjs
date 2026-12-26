// Email auth and notifications in a real browser, against the DEV MAILBOX (no email provider key: nothing is
// sent). Exactly 3 emails per run, the throttle's limit for one address in 15 minutes:
//   1 signup verification code, 2 sign-in email (code + one-tap link), 3 password reset link.
// The journey is the product's: the 3 questions on "/", sign up, the email code, the delivery address, home. Then an
// order, its notification with the reason, and the welcome note (once). Screenshots: ../docs/screenshots/auth-*.png
//   node scripts/auth-live.mjs [http://localhost:3000] [http://localhost:8000] [output folder, must exist]
import { chromium } from "playwright-core"
import sharp from "sharp"
import { onboard, addressStep, assertCleanCopy, freshPhone } from "./lib/account.mjs"

const BASE = process.argv[2] || "http://localhost:3000"
const API = process.argv[3] || "http://localhost:8000"
const OUT = process.argv[4] || "../docs/screenshots"
const email = `auth.live.${Date.now()}@example.com`
const browser = await chromium.launch({ channel: "chrome" })
let fails = 0
const log = (ok, name, detail = "") => {
  if (!ok) fails++
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  (" + detail + ")" : ""}`)
}
const mailbox = async () => (await fetch(`${API}/api/dev/mailbox?email=${encodeURIComponent(email)}`)).json()
const latest = async (subject) => (await mailbox()).find((m) => m.subject.includes(subject))
const local = (link) => BASE + new URL(link).pathname + new URL(link).search

async function fresh() {
  const ctx = await browser.newContext({ viewport: { width: 412, height: 860 }, deviceScaleFactor: 1 })
  const page = await ctx.newPage()
  page.snap = async (name) =>
    sharp(await page.screenshot()).png({ palette: true, quality: 90, effort: 8 }).toFile(`${OUT}/auth-${name}.png`)
  return page
}

// 1. the 3 questions on "/", then sign up (name, email, password), the code from mail 1 on /verify, the address
let page = await fresh()
await page.goto(BASE + "/")
await onboard(page, { diet: "veg", allergens: ["peanut"], city: "Bengaluru" })
await page.waitForURL(/\/signup/)
await assertCleanCopy(page, "signup")
await page.getByText(/Your answers/).waitFor()
log(true, "the answers come first, then sign up")
await page.getByLabel("Name").fill("Auth Live")
await page.getByLabel("Email").fill(email)
await page.getByLabel("Password").fill("first password 1")
await page.getByLabel("Mobile number").fill(freshPhone())
await page.getByRole("button", { name: "Create account" }).click()
await page.waitForURL(/\/verify/)
log(true, "signup goes to the email code screen")
const blocked = await page.evaluate(async (api) => (await fetch(`${api}/api/restaurants/R001/menu`,
  { headers: { Authorization: `Bearer ${localStorage.getItem("twiggy.token")}` } })).json(), API)
log(blocked?.error?.code === "EMAIL_NOT_VERIFIED", "the API refuses menus before the email is verified", blocked?.error?.code)
const m1 = await latest("verification")
const code1 = m1?.body.match(/\b(\d{6})\b/)?.[1]
log(!!code1, "signup sent a verification code to the dev mailbox")
await page.getByLabel("6 digit code").fill(code1)
await page.snap("1-verify")
await page.getByRole("button", { name: "Verify email" }).click()
await page.waitForURL(/\/location/)
log(true, "code verified the email, the delivery address next")
await addressStep(page, { how: "search", city: "Bengaluru" })
await page.getByRole("heading", { name: "What's on your mind?" }).waitFor()
log(new URL(page.url()).pathname === "/", "address saved: the home page")
const me = await page.evaluate(async (api) => (await fetch(`${api}/api/me`,
  { headers: { Authorization: `Bearer ${localStorage.getItem("twiggy.token")}` } })).json(), API)
log(me.diet === "veg" && me.allergens.includes("peanut") && me.addresses?.length === 1,
  "the held answers and the address were saved to the account", `${me.diet}, ${me.allergens}, ${me.addresses?.length} address`)
await page.goto(BASE + "/profile?section=notifications")
await page.getByRole("heading", { name: "Notifications" }).scrollIntoViewIfNeeded()
await page.getByRole("button", { name: "Simple" }).click()
await page.getByRole("checkbox", { name: /Rain heads up/ }).uncheck()
await page.waitForTimeout(400)
await page.snap("2-settings")
const prefs = await page.evaluate(async (api) => (await fetch(`${api}/api/me/notification-prefs`,
  { headers: { Authorization: `Bearer ${localStorage.getItem("twiggy.token")}` } })).json(), API)
log(prefs.tone === "simple" && prefs.type_toggles.rain_heads_up === false, "tone and one-tap unsubscribe saved")
const before = await page.evaluate(() => localStorage.getItem("twiggy.token"))
await page.goto(BASE + "/profile") // on a phone, Log out sits under the account list, not inside a section
await page.getByRole("button", { name: "Log out" }).click()
await page.getByRole("button", { name: "Vegetarian", exact: true }).waitFor()
const afterLogout = (await fetch(`${API}/api/me`, { headers: { Authorization: `Bearer ${before}` } })).status
log(afterLogout === 401 && new URL(page.url()).pathname === "/", "log out ends the session and returns to the first page")

// 2. passwordless: code from mail 2 in this browser, the link from the same mail in another browser
await page.goto(BASE + "/login")
await page.getByRole("button", { name: /Sign in with an email code/ }).click()
await page.getByLabel("Email").fill(email)
await page.getByRole("button", { name: "Email me a code" }).click()
await page.getByText(/If an account (exists for|has) this email/).waitFor()  // locally: "... its code is in the dev outbox"
const m2 = await latest("Sign in")
await page.getByLabel("6 digit code").fill(m2.body.match(/\b(\d{6})\b/)[1])
await page.snap("3-code")
await page.getByRole("button", { name: "Sign in with code" }).click()
await page.waitForURL(BASE + "/")
await page.goto(BASE + "/profile")
await page.getByText(email).waitFor()
log(true, "signed in with the email code")

const other = await fresh()
await other.goto(local(m2.body.match(/https?:\/\/\S+\/login\/magic\?token=\S+/)[0]))
await other.waitForURL(BASE + "/")
await other.goto(BASE + "/profile")
await other.getByText(email).waitFor()
log(true, "signed in on a second device with the one-tap link")
const again = await other.evaluate(async ([api, t]) => (await fetch(`${api}/api/auth/magic`, { method: "POST",
  headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token: t }) })).status,
  [API, new URL(m2.body.match(/https?:\/\/\S+\?token=\S+/)[0]).searchParams.get("token")])
log(again === 401, "the link works once", `second use HTTP ${again}`)

// 3. an order, then its notification with the reason (bell count first)
const token = await page.evaluate(() => localStorage.getItem("twiggy.token"))
const h = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }
const call = async (path, body) => {
  const r = await fetch(API + path, body === undefined ? { headers: h } : { method: "POST", headers: h, body: JSON.stringify(body) })
  if (!r.ok) throw new Error(`${path} HTTP ${r.status} ${await r.text()}`)
  return r.json()
}
const menu = await call("/api/restaurants/R001/menu")
const dish = menu.categories.flatMap((c) => c.dishes).find((d) => d.safe)
await call("/api/cart/items", { dish_id: dish.id, quantity: 1, replace_cart: true })
const pv = await call("/api/orders/preview", {})
const oid = (await call("/api/orders", { confirmation_id: pv.confirmation_id, acknowledge_high_value: true })).order_id
await page.goto(BASE + "/")
// the header's Alerts item (phones and desktop each have one; only one is visible at a time)
const bell = page.locator('header [aria-label^="Alerts,"]:visible')
await page.waitForFunction(() => /[1-9]\d* unread/.test(
  [...document.querySelectorAll('header [aria-label^="Alerts,"]')].find((e) => e.offsetParent)?.getAttribute("aria-label") ?? ""), null, { timeout: 8000 })
  .catch(() => {})
const label = await bell.getAttribute("aria-label")
log(/[1-9]\d* unread/.test(label), "bell shows unread notifications", label)
await bell.click()
await page.getByText(`received order ${oid}`).waitFor()
const why = await page.getByText(/^Why: Your order .* was placed/).first().textContent()
log(!!why, "order notification shows why it was sent", why)
await page.snap("4-notifications")
const inbox = await page.evaluate(async (api) => (await fetch(`${api}/api/notifications`,
  { headers: { Authorization: `Bearer ${localStorage.getItem("twiggy.token")}` } })).json(), API)
const welcomes = inbox.items.filter((n) => n.type === "welcome").length
log(welcomes === 1, "one welcome note, after the code sign in and the second device", `${welcomes} welcome`)
await assertCleanCopy(page, "notifications")

// 4. reset the password with the link from mail 3, then sign in with the new one
await page.goto(BASE + "/reset")
await page.getByLabel("Email").fill(email)
await page.getByRole("button", { name: "Email me a reset link" }).click()
await page.getByText("If an account with a password exists").waitFor()
const m3 = await latest("Reset")
await page.goto(local(m3.body.match(/https?:\/\/\S+\/reset\?token=\S+/)[0]))
await page.getByLabel("New password").fill("second password 2")
await page.getByRole("button", { name: "Set new password" }).click()
await page.getByText("Password changed").waitFor()
await page.snap("5-reset")
const oldSession = await page.evaluate(async (api) => (await fetch(`${api}/api/me`,
  { headers: { Authorization: `Bearer ${localStorage.getItem("twiggy.token")}` } })).status, API)
log(oldSession === 401, "reset signed out the old sessions", `old token HTTP ${oldSession}`)
await page.goto(BASE + "/login")
await page.getByLabel("Email").fill(email)
await page.getByLabel("Password").fill("second password 2")
await page.getByRole("button", { name: "Log in", exact: true }).click()
await page.waitForURL(BASE + "/")
log(true, "signed in with the new password")
const after = await page.evaluate(async (api) => (await fetch(`${api}/api/notifications`,
  { headers: { Authorization: `Bearer ${localStorage.getItem("twiggy.token")}` } })).json(), API)
log(after.items.filter((n) => n.type === "welcome").length === 1, "still one welcome after a password login")
log((await mailbox()).length === 3, "exactly 3 emails used", `${(await mailbox()).length} in the dev mailbox`)

await browser.close()
console.log(fails ? `${fails} FAILED` : "all passed")
process.exit(fails ? 1 : 0)

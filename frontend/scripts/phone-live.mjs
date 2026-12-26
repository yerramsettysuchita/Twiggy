/**
 * Phone numbers in a real browser (free mode, 25 Dec 2026):
 *   1. sign up through the screens with a mobile number; it shows on the profile and on an order for the rider
 *   2. the login page publishes the judges' test number and code; signing in with them opens the sample account
 *   3. an older account without a number is asked for one at its next login (/phone); a wrong number is refused;
 *      a good one is saved as "not verified" with one honest line and NO code screen (no SMS provider: a code that
 *      cannot arrive was a dead end in the owner's test), then the flow goes on; the profile badge explains why
 *   4. phone sign-in with that number says texting is off (no code screen), pointing to email or password
 *
 *   node scripts/phone-live.mjs [base] [api]          (defaults: the review servers on 3100 and 8100)
 * Screenshots at 390 and 1440 go to docs/screenshots/phase45/phone/.
 */
import { chromium } from "playwright-core"
import { mkdirSync } from "node:fs"
import { fileURLToPath } from "node:url"
import { PASSWORD, apiAccount, assertCleanCopy, freshEmail, freshPhone, uiSignup } from "./lib/account.mjs"

const BASE = process.argv[2] ?? "http://localhost:3100"
const API = process.argv[3] ?? "http://localhost:8100"
const OUT = fileURLToPath(new URL("../../docs/screenshots/phase45/phone/", import.meta.url))
mkdirSync(OUT, { recursive: true })

const results = []
const check = (name, ok, extra = "") => { results.push(ok); console.log(`${ok ? "PASS" : "FAIL"}  ${name}${extra ? `  (${extra})` : ""}`) }
const visible = (loc, timeout = 10000) => loc.first().waitFor({ timeout }).then(() => true, () => false)
const pretty = (d) => `+91 ${d.slice(0, 5)} ${d.slice(5)}`
const browser = await chromium.launch({ channel: "chrome" })

for (const width of [390, 1440]) {
  const W = `@${width}`
  const newCtx = () => browser.newContext({ viewport: { width, height: width < 600 ? 844 : 900 }, deviceScaleFactor: width < 600 ? 2 : 1, reducedMotion: "reduce" })
  const snapOf = (page) => (name) => page.screenshot({ path: `${OUT}${name}-${width}.png` })

  // ---- 1. sign up with a number
  {
    const ctx = await newCtx()
    const page = await ctx.newPage()
    const snap = snapOf(page)
    const phone = freshPhone()
    await uiSignup(page, BASE, API, { phone, onStep: async (s) => { if (s === "signup") await snap("1-signup-with-phone") } })
    await page.goto(`${BASE}/profile`)
    check(`${W} sign-up number on the profile`, await visible(page.getByText(pretty(phone))), pretty(phone))
    check(`${W} shown as not verified (no code entered)`, await visible(page.getByText("Not verified · SMS codes coming soon")))
    await snap("1-profile-phone")
    // an order carries it for the delivery partner
    const token = await page.evaluate(() => localStorage.getItem("twiggy.token"))
    const h = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }
    const menu = await (await fetch(`${API}/api/restaurants/R001/menu`, { headers: h })).json()
    const dish = menu.categories.flatMap((c) => c.dishes).find((d) => d.safe)
    await fetch(`${API}/api/cart/items`, { method: "POST", headers: h, body: JSON.stringify({ dish_id: dish.id }) })
    const pv = await (await fetch(`${API}/api/orders/preview`, { method: "POST", headers: h, body: "{}" })).json()
    const order = await (await fetch(`${API}/api/orders`, { method: "POST", headers: h, body: JSON.stringify({ confirmation_id: pv.confirmation_id, acknowledge_high_value: true }) })).json()
    await page.goto(`${BASE}/orders/${order.order_id}`)
    const line = page.getByText(/The delivery partner calls/)
    // owner audit P0.14: the order page shows the number masked (+91 98••• ••210), never in full
    const digits = phone.replace(/\D/g, "").slice(-10)
    const shown = await visible(line) ? await line.first().innerText() : ""
    check(`${W} order page shows the rider's number masked`, shown.includes(`${digits.slice(0, 2)}••• ••${digits.slice(7)}`) && !shown.includes(pretty(phone)), shown.slice(0, 80))
    await line.first().scrollIntoViewIfNeeded()
    await snap("1-order-phone")
    await ctx.close()
  }

  // ---- 2. the judges' test number
  {
    const ctx = await newCtx()
    const page = await ctx.newPage()
    const snap = snapOf(page)
    await page.goto(`${BASE}/login`)
    const box = page.getByRole("region", { name: "Try the sample account" })
    check(`${W} login page publishes the test number`, await visible(box.getByText("+91 90000 00001")) && await visible(box.getByText("246810")))
    await page.getByRole("button", { name: "Sign in with your phone" }).click()
    await page.getByLabel("Mobile number").fill("90000 00001")
    await page.getByRole("button", { name: "Get a code" }).click()
    check(`${W} test number: told no text is sent`, await visible(page.getByText(/No text is sent/)))
    await page.getByLabel("6 digit code").fill("246810")
    await snap("2-test-number")
    await page.getByRole("button", { name: "Sign in with code" }).click()
    await page.waitForURL((u) => !/\/login/.test(u.pathname), { timeout: 15000 }).catch(() => {})
    await page.goto(`${BASE}/profile`)
    check(`${W} test number opens the sample account`, await visible(page.getByText("sample@twiggy.example")))
    await assertCleanCopy(page, `${W} sample profile`)
    await ctx.close()
  }

  // ---- 3 and 4. an older account without a number
  {
    const email = freshEmail("old")
    await apiAccount(API, { email, phone: null })
    const ctx = await newCtx()
    const page = await ctx.newPage()
    const snap = snapOf(page)
    await page.goto(`${BASE}/login`)
    await page.getByLabel("Email").fill(email)
    await page.getByLabel("Password").fill(PASSWORD)
    await page.getByRole("button", { name: "Log in", exact: true }).click()
    await page.waitForURL(/\/phone/, { timeout: 15000 }).catch(() => {})
    check(`${W} older account is asked for a number at login`, /\/phone/.test(page.url()), page.url().replace(BASE, ""))
    await page.getByLabel("Mobile number").fill("12345 67890")
    check(`${W} a non-Indian number is refused on screen`, await visible(page.getByText(/does not look like an Indian mobile/))
      && await page.getByRole("button", { name: "Save number" }).isDisabled())
    await snap("3-bad-number")
    const phone = freshPhone()
    await page.getByLabel("Mobile number").fill(phone)
    await page.getByRole("button", { name: "Save number" }).click()
    const nv = page.getByRole("button", { name: /^Not verified · SMS codes coming soon/ })
    check(`${W} saved as not verified: a short chip`, await visible(nv))
    await nv.click().catch(() => {})
    check(`${W} the reason opens on tap, in one line`, await visible(page.getByText("We can't text codes yet, so your number is saved but not verified. Your delivery partner will still see it.")))
    check(`${W} no code screen for a normal number`, (await page.getByLabel("6 digit code").count()) === 0)
    await snap("3-saved-not-verified")
    await page.getByRole("button", { name: "Continue" }).click()
    await page.waitForURL((u) => !/\/phone/.test(u.pathname), { timeout: 15000 }).catch(() => {})
    check(`${W} on to the app at once`, !/\/phone/.test(page.url()), page.url().replace(BASE, ""))
    await page.goto(`${BASE}/profile`)
    const chip = page.getByRole("button", { name: /^Not verified/ })
    check(`${W} profile chip says Not verified`, await visible(chip))
    check(`${W} no separate info icon or Change link in the header`,
          (await page.getByRole("button", { name: "Why is my number not verified?" }).count()) === 0
          && (await page.getByRole("link", { name: /Change/ }).count()) === 0)
    await snap("3-profile-header")
    await chip.click()
    check(`${W} the chip itself explains why, honestly`, await visible(page.getByText("We can't text codes yet, so your number is saved but not verified. Your delivery partner will still see it.").last()))
    await snap("3-profile-not-verified")
    await chip.click()
    // changing the number happens inside Edit profile
    await page.getByRole("button", { name: "Edit profile" }).click()
    const newer = freshPhone()
    await page.getByLabel("Mobile number").fill(newer)
    await snap("3-profile-edit")
    await page.getByRole("button", { name: "Save changes" }).click()
    const digits = newer.replace(/\D/g, "").slice(-10)
    const shownAs = `+91 ${digits.slice(0, 5)} ${digits.slice(5)}`
    check(`${W} Edit profile changes the number, saved as not verified`,
          await visible(page.getByText(shownAs, { exact: true })) && await visible(page.getByText(/saved but not verified/)), shownAs)
    const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    check(`${W} no sideways scroll`, extra <= 0, `${extra}px`)
    await ctx.close()

    const ctx2 = await newCtx()
    const p2 = await ctx2.newPage()
    await p2.goto(`${BASE}/login`)
    await p2.getByRole("button", { name: "Sign in with your phone" }).click()
    await p2.getByLabel("Mobile number").fill(phone)
    await p2.getByRole("button", { name: "Get a code" }).click()
    check(`${W} phone sign-in: texting is off, said plainly`, await visible(p2.getByText(/We can't text codes yet, so signing in by phone works only with the judges' test number/)))
    check(`${W} phone sign-in: no code screen for a normal number`, (await p2.getByLabel("6 digit code").count()) === 0)
    await ctx2.close()
  }
}
await browser.close()
const passed = results.filter(Boolean).length
console.log(`phone live: ${passed}/${results.length} checks passed; screenshots in docs/screenshots/phase45/phone/`)
process.exit(passed === results.length ? 0 : 1)

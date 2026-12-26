/**
 * Batch G quick items and the "What makes Twiggy different" page, in a real browser at 390 and 1440 px:
 *   - menu "Veg only" switch for a non-veg profile (hides non-veg dishes; not offered to a veg profile);
 *   - rotating search hints on home (they move; they stay still with reduced motion);
 *   - the live order pill (status and minutes from the server, opens tracking, hidden on that order's page);
 *   - /different is public, every promise is there, and the fee figure carries its date and sources.
 *
 *   node scripts/batch-g-live.mjs [base] [api]
 * Output: docs/screenshots/batch-g/
 */
import { chromium } from "playwright-core"
import { mkdirSync } from "node:fs"
import { fileURLToPath } from "node:url"
import { apiAccount, assertCleanCopy, signInWith } from "./lib/account.mjs"

const BASE = process.argv[2] ?? "http://localhost:3100"
const API = process.argv[3] ?? "http://localhost:8100"
const OUT = fileURLToPath(new URL("../../docs/screenshots/batch-g/", import.meta.url))
mkdirSync(OUT, { recursive: true })

const results = []
function check(name, ok, detail = "") {
  results.push(!!ok)
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  (${detail})` : ""}`)
}
const call = async (token, path, body) => (await fetch(API + path, {
  method: body === undefined ? "GET" : "POST", body: body === undefined ? undefined : JSON.stringify(body),
  headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
})).json()

const browser = await chromium.launch({ channel: "chrome" })
for (const [vp, width, height] of [["390", 390, 844], ["1440", 1440, 900]]) {
  const W = `@${vp}`
  const newCtx = (motion = "reduce") => browser.newContext({ viewport: { width, height }, deviceScaleFactor: width < 600 ? 2 : 1, reducedMotion: motion })

  // 1. Veg only on a menu: a non-veg profile gets the switch; it hides non-veg dishes
  {
    const token = await apiAccount(API, { diet: "nonveg", city: "Bengaluru" })
    const ctx = await newCtx()
    await signInWith(ctx, token)
    const page = await ctx.newPage()
    await page.goto(BASE + "/restaurants/R001")
    const veg = page.getByRole("switch", { name: "Veg only" })
    await veg.waitFor({ timeout: 15000 })
    const marks = () => page.locator("main").getByRole("img", { name: "Non-vegetarian" }).count()
    const before = await marks()
    await veg.check()
    await page.waitForTimeout(300)
    const after = await marks()
    check(`${W} menu "Veg only" hides non-veg dishes for a non-veg profile`, before > 0 && after === 0, `${before} -> ${after} non-veg marks`)
    await page.screenshot({ path: `${OUT}1-menu-veg-only-${vp}.png` })
    await ctx.close()
  }
  {
    const token = await apiAccount(API, { diet: "veg", city: "Bengaluru" })
    const ctx = await newCtx()
    await signInWith(ctx, token)
    const page = await ctx.newPage()
    await page.goto(BASE + "/restaurants/R001")
    await page.locator("article").first().waitFor({ timeout: 15000 })  // the menu has rendered its dishes
    check(`${W} a veg profile is not offered "Veg only" (it already sees veg only)`, (await page.getByRole("switch", { name: "Veg only" }).count()) === 0)
    await ctx.close()
  }

  // 2. rotating search hints: move with motion allowed, still with reduced motion
  const token = await apiAccount(API, { diet: "veg", city: "Bengaluru" })
  for (const motion of ["no-preference", "reduce"]) {
    const ctx = await newCtx(motion)
    await signInWith(ctx, token)
    const page = await ctx.newPage()
    await page.goto(BASE + "/")
    const box = page.getByLabel("Search dishes or restaurants").first()
    await box.waitFor()
    const first = await box.getAttribute("placeholder")
    await page.waitForTimeout(3600)
    const later = await box.getAttribute("placeholder")
    if (motion === "reduce") check(`${W} search hint stays still with reduced motion`, first === later, first)
    else check(`${W} search hints rotate`, first !== later, `${first} -> ${later}`)
    await ctx.close()
  }

  // 3. the live order pill
  {
    const menu = await call(token, "/api/restaurants/R001/menu")
    const dish = menu.categories.flatMap((c) => c.dishes).find((d) => d.safe)
    await call(token, "/api/cart/items", { dish_id: dish.id, quantity: 1, replace_cart: true })
    const pv = await call(token, "/api/orders/preview", {})
    const order = await call(token, "/api/orders", { confirmation_id: pv.confirmation_id })
    const ctx = await newCtx()
    await signInWith(ctx, token)
    const page = await ctx.newPage()
    await page.goto(BASE + "/")
    const pill = page.getByRole("link", { name: /Track$/ }).filter({ hasText: order.restaurant_name })
    const shown = await pill.waitFor({ timeout: 10000 }).then(() => true, () => false)
    const text = shown ? (await pill.innerText()).replace(/\s+/g, " ") : ""
    check(`${W} live order pill: the server's status, restaurant and minutes`, shown && /(Order placed|Restaurant accepted|being prepared|on the way)/.test(text) && /\d+-\d+ min/.test(text), text)
    await page.screenshot({ path: `${OUT}2-live-order-pill-${vp}.png` })
    await pill.click()
    await page.waitForURL(new RegExp(`/orders/${order.order_id}`), { timeout: 10000 })
    check(`${W} the pill opens tracking, and is hidden on that page`, (await page.getByRole("link", { name: /Track$/ }).count()) === 0)
    await ctx.close()
  }

  // 4. /different: public, every promise, the fee figure with its date and sources
  {
    const ctx = await newCtx()
    const page = await ctx.newPage()
    await page.goto(BASE + "/different")
    await page.getByRole("heading", { level: 1, name: "What makes Twiggy different" }).waitFor({ timeout: 10000 })
    const heads = await page.getByRole("heading", { level: 2 }).allInnerTexts()
    check(`${W} /different is public and has every promise`, ["An honest bill", "Safety in code, not in a prompt", "An AI that asks before it acts",
      "Small things that matter", "Proof, and what is not built"].every((h) => heads.includes(h)), heads.join(" | "))
    const body = await page.locator("main").innerText()
    check(`${W} the fee figure says approximate, the date, and links its sources`,
          /about ₹17\.58 per order including GST \(approximate, reported on 24 Mar 2026/.test(body)
          && (await page.locator('a[href^="https://www.businesstoday.in"], a[href^="https://inc42.com"]').count()) === 3)
    await page.screenshot({ path: `${OUT}3-different-${vp}.png`, fullPage: true })
    await assertCleanCopy(page, `different ${vp}`).then(() => check(`${W} clean copy`, true), (e) => check(`${W} clean copy`, false, e.message))
    const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    check(`${W} no sideways scroll`, extra <= 0, `${extra}px`)
    await ctx.close()
  }
}
await browser.close()
const passed = results.filter(Boolean).length
console.log(`batch g live: ${passed}/${results.length} checks passed; screenshots in docs/screenshots/batch-g/`)
process.exit(passed === results.length ? 0 : 1)

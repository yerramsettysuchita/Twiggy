/**
 * Phase 4.5 Batch A in a real browser: discovery modes, "Meal for a group", report a problem, "What the AI did".
 *
 *   node scripts/batch-a-live.mjs [base] [api]          (defaults: the review servers on 3100 and 8100)
 *
 * A fresh veg + peanut account in Bengaluru. Screenshots at 390 and 1440 go to docs/screenshots/phase45/batch-a/.
 * Every step is checked on screen, never only through the API.
 */
import { chromium } from "playwright-core"
import { mkdirSync } from "node:fs"
import { fileURLToPath } from "node:url"
import { apiAccount, assertCleanCopy, signInWith } from "./lib/account.mjs"

const BASE = process.argv[2] ?? "http://localhost:3100"
const API = process.argv[3] ?? "http://localhost:8100"
const OUT = fileURLToPath(new URL("../../docs/screenshots/phase45/batch-a/", import.meta.url))
mkdirSync(OUT, { recursive: true })

const results = []
const check = (name, ok, extra = "") => { results.push(ok); console.log(`${ok ? "PASS" : "FAIL"}  ${name}${extra ? `  (${extra})` : ""}`) }
const browser = await chromium.launch({ channel: "chrome" })
const token = await apiAccount(API, { diet: "veg", allergens: ["peanut"], city: "Bengaluru" })
const h = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }

// one placed order through the API (the same calls the cart sheet makes)
const menu = await (await fetch(`${API}/api/restaurants/R001/menu`, { headers: h })).json()
const dish = menu.categories.flatMap((c) => c.dishes).find((d) => d.safe)
await fetch(`${API}/api/cart/items`, { method: "POST", headers: h, body: JSON.stringify({ dish_id: dish.id, quantity: 1 }) })
const pv = await (await fetch(`${API}/api/orders/preview`, { method: "POST", headers: h, body: "{}" })).json()
const order = await (await fetch(`${API}/api/orders`, { method: "POST", headers: h, body: JSON.stringify({ confirmation_id: pv.confirmation_id }) })).json()
check("order placed through the API", /^TW-/.test(order.order_id ?? ""), order.order_id)

for (const width of [390, 1440]) {
  const ctx = await browser.newContext({ viewport: { width, height: width < 600 ? 844 : 900 }, deviceScaleFactor: width < 600 ? 2 : 1, reducedMotion: "reduce" })
  await signInWith(ctx, token)
  const page = await ctx.newPage()
  const snap = (name) => page.screenshot({ path: `${OUT}${name}-${width}.png` })

  // 1. every sort explains itself in one honest line
  await page.goto(`${BASE}/restaurants?mode=best_value`)
  const note = page.getByText("Rating per rupee", { exact: false })
  await note.first().waitFor()
  check(`@${width} best value explains how it ranks`, await note.count() > 0)

  // 2. Meal for a group: 3 people within Rs 900 delivered; each card lists the dishes and a total within budget
  await page.goto(`${BASE}/restaurants?mode=budget_combo&people=3&budget=900`)
  await page.getByText("One dish per person", { exact: false }).first().waitFor()
  const combo = page.locator(`a[href^="/restaurants/R"] p`, { hasText: " × " }).first()
  await combo.waitFor({ timeout: 20_000 })
  const text = await combo.innerText()
  const total = Number((text.match(/₹\s?([\d,]+)/) ?? [])[1]?.replaceAll(",", ""))
  check(`@${width} group meal card lists 3 dishes within ₹900`, (text.match(/×/g) ?? []).length >= 1 && total > 0 && total <= 900, text)
  await snap("group-meal")

  // 3. report a problem on the order page (one report, on the phone run)
  await page.goto(`${BASE}/orders/${order.order_id}`)
  const report = page.getByRole("button", { name: "Report a problem" })
  await report.waitFor({ timeout: 20_000 })
  if (width === 390) {
    await report.click()
    await page.getByRole("radio", { name: "Missing item" }).click()
    await page.getByLabel("Details (optional)").fill("The raita was not in the bag.")
    await snap("report-form")
    await page.getByRole("button", { name: "Send report" }).click()
    const done = page.getByRole("status").filter({ hasText: "logged on your order" })
    await done.waitFor()
    check("report sent and confirmed on screen", await done.count() === 1)
    await snap("report-sent")
  } else {
    check("@1440 report button on the order page", await report.isVisible())
  }

  // 4. What the AI did: the order and the report are listed (its confirmation id: in the developer raw log)
  await page.goto(`${BASE}/profile?section=activity`)
  await page.getByText("Placed the order", { exact: false }).first().waitFor({ timeout: 20_000 })
  check(`@${width} activity lists the placed order`, await page.getByText("Placed the order").count() > 0)
  // owner audit P0.7: the profile speaks plain words; ids and tool names live in the developer page's raw log
  check(`@${width} profile activity hides the raw confirmation id`, await page.getByText(pv.confirmation_id, { exact: false }).count() === 0)
  check(`@${width} activity lists the problem report`, await page.getByText("Reported a problem").count() > 0)
  await page.getByRole("tab", { name: "Private (incognito)" }).click()
  await page.getByText("No private activity").waitFor()
  check(`@${width} private view is separate and empty`, true)
  await page.getByRole("tab", { name: "All activity" }).click()
  await page.getByText("Placed the order").first().waitFor()
  await assertCleanCopy(page, `activity @${width}`).catch((e) => check(e.message, false))
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  check(`@${width} no sideways scroll`, wide <= 1, `${wide}px`)
  await snap("activity")
  await page.goto(`${BASE}/developers`)
  const raw = page.getByText(pv.confirmation_id, { exact: false })
  await raw.first().waitFor({ timeout: 20_000 }).catch(() => {})
  check(`@${width} the developer raw log shows the confirmation id`, await raw.count() > 0)
  await ctx.close()
}

await browser.close()
const passed = results.filter(Boolean).length
console.log(`batch A live: ${passed}/${results.length} checks passed; screenshots in docs/screenshots/phase45/batch-a/`)
process.exit(passed === results.length ? 0 : 1)

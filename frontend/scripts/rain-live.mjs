/**
 * D5 rain mode in a real browser, at 390 and 1440 px:
 *   - home offers "Raining where you are?"; turning it on shows an honest note (extra time, no rain fee, until when);
 *   - delivery times on the restaurant cards get longer; the bill for the same cart stays the same to the rupee;
 *   - the cart's bill shows the rain line; "Turn off" brings the usual times back.
 * Weather stays off (the default): only the user's own report turns rain mode on, so no network weather call.
 *
 *   node scripts/rain-live.mjs [base] [api]
 * Output: docs/screenshots/rain/
 */
import { chromium } from "playwright-core"
import { mkdirSync } from "node:fs"
import { fileURLToPath } from "node:url"
import { apiAccount, assertCleanCopy, signInWith } from "./lib/account.mjs"

const BASE = process.argv[2] ?? "http://localhost:3100"
const API = process.argv[3] ?? "http://localhost:8100"
const OUT = fileURLToPath(new URL("../../docs/screenshots/rain/", import.meta.url))
mkdirSync(OUT, { recursive: true })

const results = []
function check(name, ok, detail = "") {
  results.push(!!ok)
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  (${detail})` : ""}`)
}
const call = async (token, path, init = {}) => {
  const r = await fetch(API + path, { ...init, headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}`, ...(init.headers ?? {}) } })
  return r.json()
}
const etas = async (token) => Object.fromEntries((await call(token, "/api/restaurants?limit=50")).restaurants.map((c) => [c.id, c.eta.high_min]))
/** the ETA on one restaurant's card ("31-42 min"): the same card before and after, whatever the order on screen */
const cardEta = async (page, id) => {
  const text = await page.locator(`main a[href^="/restaurants/${id}"]`).first().innerText().catch(() => "")
  return (/(\d+)\s*[-–]\s*(\d+) min/.exec(text) ?? [""])[0]
}

const browser = await chromium.launch({ channel: "chrome" })
for (const [vp, width, height] of [["390", 390, 844], ["1440", 1440, 900]]) {
  const W = `@${vp}`
  const token = await apiAccount(API, { diet: "veg", city: "Bengaluru" })
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: width < 600 ? 2 : 1, reducedMotion: "reduce" })
  await signInWith(ctx, token)
  // one dish in the cart before the page loads, and its bill while it is dry
  await call(token, "/api/cart/items", { method: "POST", body: JSON.stringify({ dish_id: "D0001", quantity: 1 }) })
  const dryBill = (await call(token, "/api/orders/preview", { method: "POST" })).bill
  const dry = await etas(token)
  const page = await ctx.newPage()
  await page.goto(BASE + "/")
  await page.getByRole("heading", { name: "What's on your mind?" }).waitFor()

  const ask = page.getByRole("button", { name: /Raining where you are\?/ })
  check(`${W} home offers rain mode`, await ask.isVisible())
  await page.screenshot({ path: `${OUT}1-home-dry-${vp}.png` })
  const shownId = await page.locator('main a[href^="/restaurants/R"]').first().getAttribute("href").then((h) => /R\d{3}/.exec(h ?? "")?.[0])
  const dryLabel = await cardEta(page, shownId)
  await ask.click()
  const note = page.getByRole("status").filter({ hasText: "Rain mode is on." })
  check(`${W} on: honest note (extra time so riders can ride safely, no rain fee, until when)`,
        await note.waitFor({ timeout: 8000 }).then(() => true, () => false)
        && /No rain fee, ever\./.test(await note.innerText()) && /On until/.test(await note.innerText()))
  let wetLabel = dryLabel
  for (let i = 0; i < 40 && wetLabel === dryLabel; i++) { await page.waitForTimeout(250); wetLabel = await cardEta(page, shownId) }
  const wet = await etas(token)
  const longer = Object.keys(dry).every((id) => wet[id] > dry[id])
  check(`${W} every restaurant's delivery time is longer (server)`, longer, `R001 ${dry.R001} -> ${wet.R001} min`)
  const high = (label) => Number(/(\d+) min/.exec(label)?.[1] ?? 0)
  check(`${W} the same card on screen shows the longer time`, !!dryLabel && high(wetLabel) > high(dryLabel), `${shownId}: ${dryLabel} -> ${wetLabel}`)
  await page.screenshot({ path: `${OUT}2-home-rain-on-${vp}.png` })

  const wetPreview = await call(token, "/api/orders/preview", { method: "POST" })
  check(`${W} same cart, same bill to the rupee (no rain fee)`, JSON.stringify(wetPreview.bill) === JSON.stringify(dryBill), `₹${dryBill.total} -> ₹${wetPreview.bill.total}`)
  check(`${W} every bill says rain fees are not charged`, wetPreview.bill.not_charged.includes("rain fee"))

  // the cart: the bill with the rain line
  await page.getByRole("button", { name: /^Cart, 1 item/ }).first().click()  // the bill is on the cart itself (one-tap checkout)
  const rainLine = page.getByText("Rain mode: extra time so the rider can ride safely. Same bill, no rain fee.")
  check(`${W} the cart's bill shows the rain line`, await rainLine.waitFor({ timeout: 10000 }).then(() => true, () => false))
  await page.screenshot({ path: `${OUT}3-cart-rain-${vp}.png` })
  await page.keyboard.press("Escape")

  await page.getByRole("button", { name: "Turn off" }).click()
  check(`${W} "Turn off" brings the usual times back`, await ask.waitFor({ timeout: 8000 }).then(() => true, () => false)
        && JSON.stringify(await etas(token)) === JSON.stringify(dry))
  await assertCleanCopy(page, `rain ${vp}`).then(() => check(`${W} clean copy`, true), (e) => check(`${W} clean copy`, false, e.message))
  const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  check(`${W} no sideways scroll`, extra <= 0, `${extra}px`)
  await ctx.close()
}
await browser.close()
const passed = results.filter(Boolean).length
console.log(`rain live: ${passed}/${results.length} checks passed; screenshots in docs/screenshots/rain/`)
process.exit(passed === results.length ? 0 : 1)

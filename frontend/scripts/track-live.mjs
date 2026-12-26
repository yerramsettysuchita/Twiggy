// Live tracking in a real browser: a new account places a real order through the API, then the order page is watched
// as the SSE stream moves it along. Screenshots into ../docs/screenshots/track-*.png. No LLM is called.
// Start the backend with ORDER_SIM_SPEED=30 (30x faster order simulator) so a whole delivery takes about 2 minutes:
//   ORDER_SIM_SPEED=30 uvicorn app.main:app --port 8000      and      npx next start -p 3000
//   node scripts/track-live.mjs [http://localhost:3000] [http://localhost:8000]
import { chromium } from "playwright-core"
import { mkdirSync } from "node:fs"
import sharp from "sharp"
import { apiAccount, signInWith } from "./lib/account.mjs"

const BASE = process.argv[2] || "http://localhost:3000"
const API = process.argv[3] || "http://localhost:8000"
const OUT = process.env.CHECK_OUT || "../docs/screenshots"  // CHECK_OUT: write somewhere else on check runs
mkdirSync(OUT, { recursive: true })
const browser = await chromium.launch({ channel: "chrome" })
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
                                       deviceScaleFactor: 2 })
const page = await ctx.newPage()
const report = []
const check = (name, ok, detail = "") => {
  report.push(ok)
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  (" + detail + ")" : ""}`)
}
async function snap(name) {
  await sharp(await page.screenshot()).png({ palette: true, quality: 90, effort: 8 }).toFile(`${OUT}/track-${name}.png`)
}

// a new, verified account with a saved address (sign up through the dev mailbox), signed in before the page loads
await signInWith(ctx, await apiAccount(API, { diet: "veg", city: "Bengaluru" }))
await page.goto(BASE + "/")
await page.getByRole("heading", { name: "What's on your mind?" }).waitFor()

// place a real order with the account's own token (the same calls the cart sheet makes)
const orderId = await page.evaluate(async (api) => {
  const h = { Authorization: `Bearer ${localStorage.getItem("twiggy.token")}`, "Content-Type": "application/json" }
  const menu = await (await fetch(`${api}/api/restaurants/R001/menu`, { headers: h })).json()
  const dish = menu.categories.flatMap((c) => c.dishes).find((d) => d.safe)
  await fetch(`${api}/api/cart/items`, { method: "POST", headers: h, body: JSON.stringify({ dish_id: dish.id, quantity: 1 }) })
  const pv = await (await fetch(`${api}/api/orders/preview`, { method: "POST", headers: h, body: "{}" })).json()
  const o = await (await fetch(`${api}/api/orders`, { method: "POST", headers: h,
                                                      body: JSON.stringify({ confirmation_id: pv.confirmation_id }) })).json()
  return o.order_id
}, API)
check("order placed through the API", /^TW-/.test(orderId || ""), orderId)

await page.goto(`${BASE}/orders/${orderId}`)
await page.getByText("Live", { exact: true }).waitFor({ timeout: 20_000 })
await page.waitForTimeout(1500) // tiles
await snap("1-placed")
check("page shows the live badge and the map", await page.locator(".leaflet-container").count() === 1)
check("OpenStreetMap attribution visible", await page.getByText("OpenStreetMap").count() > 0)

const headline = page.locator("h1")
const seen = new Set([await headline.innerText()])
let shotRider = false
const t0 = Date.now()
while (Date.now() - t0 < 240_000) {
  await page.waitForTimeout(2000)
  const h = await headline.innerText()
  if (!seen.has(h)) {
    seen.add(h)
    console.log("   stage:", h)
  }
  if (!shotRider && /on the way|Arriving/i.test(h)) {
    await page.waitForTimeout(2500)
    await snap("2-on-the-way")
    shotRider = true
    check("rider marker on the map while on the way", await page.locator(".leaflet-marker-icon").count() === 3)
    check("fictional rider card with initials", await page.getByText("Fictional rider").count() === 1)
  }
  if (/At your door/i.test(h)) {
    await snap("3-at-door")
    check("handover code shown to the owner at the door", await page.getByText("Handover code").count() === 1)
    break
  }
}
check("the stream moved the page through several stages without a reload", seen.size >= 4, [...seen].join(" > "))
await browser.close()
const failed = report.filter((ok) => !ok).length
console.log(`\n${report.length - failed}/${report.length} checks passed`)
process.exit(failed ? 1 : 0)

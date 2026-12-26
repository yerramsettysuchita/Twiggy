/**
 * D1 mood to meal in a real browser, at 390 and 1440 px:
 *   - home asks "What are you in the mood for?"; a mood shows 3 picks, each with reasons, the all-in price and the time;
 *   - the price shown is the real bill (the same number the cart's preview gives for that dish alone);
 *   - "Add" puts the pick in the cart through the normal cart checks;
 *   - where a mood has nothing safe (late night in Bengaluru: no kitchen there is open past midnight), it says so.
 *
 *   node scripts/mood-live.mjs [base] [api]
 * Output: docs/screenshots/mood/
 */
import { chromium } from "playwright-core"
import { mkdirSync } from "node:fs"
import { fileURLToPath } from "node:url"
import { apiAccount, assertCleanCopy, signInWith } from "./lib/account.mjs"

const BASE = process.argv[2] ?? "http://localhost:3100"
const API = process.argv[3] ?? "http://localhost:8100"
const OUT = fileURLToPath(new URL("../../docs/screenshots/mood/", import.meta.url))
mkdirSync(OUT, { recursive: true })

const results = []
function check(name, ok, detail = "") {
  results.push(!!ok)
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  (${detail})` : ""}`)
}
const call = async (token, path, init = {}) =>
  (await fetch(API + path, { ...init, headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` } })).json()

const browser = await chromium.launch({ channel: "chrome" })
for (const [vp, width, height] of [["390", 390, 844], ["1440", 1440, 900]]) {
  const W = `@${vp}`
  const token = await apiAccount(API, { diet: "veg", allergens: ["peanut"], city: "Bengaluru" })
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: width < 600 ? 2 : 1, reducedMotion: "reduce" })
  await signInWith(ctx, token)
  const page = await ctx.newPage()
  await page.goto(BASE + "/")
  const section = page.getByRole("region", { name: "What are you in the mood for?" })
  await section.waitFor()
  await section.scrollIntoViewIfNeeded()
  await section.getByRole("button", { name: "Comfort food" }).click()
  const cards = section.getByRole("listitem").filter({ has: page.getByRole("button", { name: /^Add / }) })
  await cards.first().waitFor({ timeout: 10000 })
  const api = await call(token, "/api/mood/comfort")
  check(`${W} a mood shows 3 picks`, (await cards.count()) === 3 && api.picks.length === 3)
  const firstText = await cards.first().innerText()
  check(`${W} each pick says why, the all-in price and the time`,
        firstText.includes(api.picks[0].reasons[0]) && firstText.includes(`₹${api.picks[0].total_if_ordered_alone}`) && /\d+-\d+ min/.test(firstText))
  check(`${W} the chosen mood is marked`, (await section.getByRole("button", { name: "Comfort food" }).getAttribute("aria-pressed")) === "true")
  await page.screenshot({ path: `${OUT}1-comfort-${vp}.png` })

  const firstPick = section.getByRole("listitem").filter({ hasText: api.picks[0].dish_name }).first()
  await firstPick.getByRole("button", { name: /^Add / }).click()
  await firstPick.getByText("Added").waitFor({ timeout: 8000 })
  const preview = await call(token, "/api/orders/preview", { method: "POST" })
  check(`${W} "Add" fills the cart, and the price shown is the real bill`, preview.bill?.total === api.picks[0].total_if_ordered_alone,
        `shown ₹${api.picks[0].total_if_ordered_alone}, bill ₹${preview.bill?.total}`)

  await section.getByRole("button", { name: "Late-night hunger" }).click()
  const honest = section.getByText(/No safe picks for this mood in Bengaluru right now \(no restaurant here is open past midnight\); nothing was relaxed/)
  check(`${W} late night in Bengaluru: said honestly, nothing relaxed`, await honest.waitFor({ timeout: 8000 }).then(() => true, () => false))
  const opens = section.getByRole("list", { name: "Safe places that open earliest" }).getByRole("listitem")
  const lateApi = await call(token, "/api/mood/late")
  check(`${W} late night: the 3 safe places that open earliest, with their hours`,
        (await opens.count()) === 3 && lateApi.opens_earliest.length === 3 &&
        (await opens.first().innerText()).includes(`Opens ${lateApi.opens_earliest[0].opens_at}`) &&
        (await opens.first().innerText()).includes(lateApi.opens_earliest[0].restaurant_name))
  await opens.first().scrollIntoViewIfNeeded()
  await page.screenshot({ path: `${OUT}2-late-night-honest-${vp}.png` })
  await assertCleanCopy(page, `mood ${vp}`).then(() => check(`${W} clean copy`, true), (e) => check(`${W} clean copy`, false, e.message))
  const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  check(`${W} no sideways scroll`, extra <= 0, `${extra}px`)
  await ctx.close()
}
await browser.close()
const passed = results.filter(Boolean).length
console.log(`mood live: ${passed}/${results.length} checks passed; screenshots in docs/screenshots/mood/`)
process.exit(passed === results.length ? 0 : 1)

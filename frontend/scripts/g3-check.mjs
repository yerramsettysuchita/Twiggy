// Check: after Genie places an order, live status lines appear in the chat (G3). Mock Genie is fine.
//   node scripts/g3-check.mjs http://localhost:3200 http://localhost:8200 [--runs 5]
// Each run starts a fresh Genie conversation, orders, needs the "Live order updates" list with at least one line
// within 15 s, then cancels the order (so the account's daily cap is never reached). Passes only if every
// run passes. The race it guards against: the panel opened the updates stream before the turn's state was saved.
import { tmpdir } from "node:os"
import { join } from "node:path"
import { chromium } from "playwright-core"
import { apiAccount, signInWith } from "./lib/account.mjs"
const args = process.argv.slice(2)
const runsAt = args.indexOf("--runs")
const RUNS = runsAt >= 0 ? Number(args[runsAt + 1]) : 1
const [BASE = "http://localhost:3200", API = "http://localhost:8200"] = args.filter((a, i) => !a.startsWith("--") && !(runsAt >= 0 && i === runsAt + 1))
// a fresh account (veg, no peanuts), so spend from earlier runs on the same database never trips the daily cap
const token = await apiAccount(API, { diet: "veg", allergens: ["peanut"], name: "G3 Check", budget: 1000 })
const auth = { Authorization: `Bearer ${token}` }
const browser = await chromium.launch({ channel: "chrome" })
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
await signInWith(ctx, token)
const page = await ctx.newPage()
let passed = 0
for (let run = 1; run <= RUNS; run++) {
  await fetch(API + "/api/cart", { method: "DELETE", headers: auth })
  await page.goto(BASE + "/")
  await page.evaluate(() => sessionStorage.removeItem("twiggy.genie.conv")) // a fresh conversation every run
  await page.reload()
  await page.getByRole("button", { name: "Genie", exact: true }).first().click()
  const genie = page.getByRole("region", { name: "Genie, your food assistant" })
  const settle = async () => { await page.waitForTimeout(400); await genie.locator(".animate-spin").first().waitFor({ state: "detached", timeout: 60000 }).catch(() => {}); await page.waitForTimeout(400) }
  let ok = false, lines = [], orderId = null, note = ""
  try {
    await genie.getByLabel("Message Genie").fill("one veg thali please")
    await genie.getByRole("button", { name: "Send" }).click(); await settle()
    await genie.getByRole("button", { name: /Confirm and place/ }).click(); await settle()
    const placedText = await genie.getByText(/Order #\S+ placed/).first().innerText({ timeout: 30000 })
    orderId = placedText.match(/#(\S+)/)?.[1] ?? null
    const live = genie.getByRole("list", { name: "Live order updates" })
    await live.locator("li").first().waitFor({ timeout: 15000 })
    lines = await live.locator("li").allInnerTexts()
    ok = lines.length >= 1
  } catch (e) {
    note = String(e.message ?? e).split("\n")[0]
    await page.screenshot({ path: join(tmpdir(), `g3-run${run}-fail.png`) })
  }
  if (orderId) await fetch(`${API}/api/orders/${orderId}/cancel`, { method: "POST", headers: auth }).catch(() => {})
  if (ok) passed++
  console.log(`run ${run}: ${ok ? "PASS" : "FAIL"} order ${orderId ?? "-"}, live lines ${lines.length}${lines[0] ? `: ${lines[0]}` : ""}${note ? ` (${note})` : ""}`)
}
console.log(`${passed}/${RUNS} runs showed live order updates`)
await browser.close()
process.exit(passed === RUNS ? 0 : 1)

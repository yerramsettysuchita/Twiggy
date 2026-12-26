/**
 * Phase 4.5 Batch B in a real browser (Wave 1):
 *   B1 order replay, B2 explain my bill (tap a line, English and Hinglish), B3 price promise (the cart changes after
 *   the preview: nothing is placed), B4 allergy card, B5 connected apps (connect, key once, security notification,
 *   last action, revoke), B6 incognito order (private activity view), B7 eatlists (save from the cart, reorder from
 *   Favourites, and through Genie), B8 is covered by pytest (it needs an order dated last Friday).
 *
 *   node scripts/batch-b-live.mjs [base] [api]          (defaults: the review servers on 3100 and 8100, mock Genie)
 *
 * A fresh veg + peanut account in Bengaluru per width. Screenshots at 390 and 1440 go to
 * docs/screenshots/phase45/batch-b/. Every step is checked on screen.
 */
import { chromium } from "playwright-core"
import { mkdirSync } from "node:fs"
import { fileURLToPath } from "node:url"
import { apiAccount, assertCleanCopy, signInWith } from "./lib/account.mjs"

const BASE = process.argv[2] ?? "http://localhost:3100"
const API = process.argv[3] ?? "http://localhost:8100"
const OUT = fileURLToPath(new URL("../../docs/screenshots/phase45/batch-b/", import.meta.url))
mkdirSync(OUT, { recursive: true })

const results = []
const check = (name, ok, extra = "") => { results.push(ok); console.log(`${ok ? "PASS" : "FAIL"}  ${name}${extra ? `  (${extra})` : ""}`) }
const visible = (loc, timeout = 8000) => loc.first().waitFor({ timeout }).then(() => true, () => false)
const browser = await chromium.launch({ channel: "chrome" })

async function apiFor(token) {
  const h = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }
  const call = async (method, path, body) => {
    const r = await fetch(`${API}${path}`, { method, headers: h, body: body === undefined ? undefined : JSON.stringify(body) })
    return { status: r.status, data: await r.json().catch(() => null) }
  }
  return call
}

for (const width of [390, 1440]) {
  const W = `@${width}`
  const token = await apiAccount(API, { diet: "veg", allergens: ["peanut"], city: "Bengaluru" })
  const call = await apiFor(token)
  const menu = (await call("GET", "/api/restaurants/R001/menu")).data
  const safe = menu.categories.flatMap((c) => c.dishes).filter((d) => d.safe)
  await call("POST", "/api/cart/items", { dish_id: safe[0].id, quantity: 1 })
  const pv = (await call("POST", "/api/orders/preview", {})).data
  const order = (await call("POST", "/api/orders", { confirmation_id: pv.confirmation_id })).data

  const ctx = await browser.newContext({ viewport: { width, height: width < 600 ? 844 : 900 }, deviceScaleFactor: width < 600 ? 2 : 1,
                                         reducedMotion: "reduce", permissions: ["clipboard-read", "clipboard-write"] })
  await signInWith(ctx, token)
  const page = await ctx.newPage()
  const snap = (name, full = false) => page.screenshot({ path: `${OUT}${name}-${width}.png`, fullPage: full })
  const noSideScroll = async (where) => {
    const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    check(`${W} ${where}: no sideways scroll`, extra <= 0, `${extra}px`)
  }

  // ---- B4 allergy card, B2 explain my bill, B1 replay: the order page
  await page.goto(`${BASE}/orders/${order.order_id}`)
  const card = page.getByRole("region", { name: "Allergy card for the kitchen" })
  check(`${W} B4 allergy card on the order page`, await visible(card))
  check(`${W} B4 card reads VEG · NO PEANUTS`, /VEG · NO PEANUTS?/.test(await card.innerText()), (await card.innerText()).split("\n")[1])
  check(`${W} B4 print button`, await visible(card.getByRole("button", { name: "Print" })))
  await page.getByRole("button", { name: "Explain my bill" }).click()
  const bill = page.getByRole("region", { name: "Explain my bill" })
  const firstLine = bill.locator("li button").first()
  await firstLine.waitFor()
  await firstLine.click()
  const en = (await bill.locator("li p").first().innerText()).trim()
  check(`${W} B2 tapping a line explains it`, en.length > 20, en.slice(0, 70))
  await bill.getByRole("radio", { name: "Hinglish" }).click()
  await page.waitForTimeout(600)
  await bill.locator("li button").first().click().catch(() => {})
  const hi = await bill.locator("li p").first().innerText().catch(() => "")
  if (!hi) { await bill.locator("li button").first().click(); }
  const hinglish = (await bill.locator("li p").first().innerText().catch(() => "")).trim()
  check(`${W} B2 Hinglish explanation differs`, hinglish.length > 10 && hinglish !== en, hinglish.slice(0, 70))
  await bill.scrollIntoViewIfNeeded()
  await snap("b2-explain-bill")
  const replay = page.getByRole("region", { name: "How this order happened" })
  await replay.scrollIntoViewIfNeeded()
  const steps = await replay.locator("ol > li").count()
  check(`${W} B1 replay lists the steps`, steps >= 3, `${steps} steps`)
  await replay.getByRole("button", { name: "Replay" }).click()
  await replay.getByRole("button", { name: /Copy link/ }).click()
  check(`${W} B1 copy link`, await visible(replay.getByRole("button", { name: /Link copied/ })))
  const copied = await page.evaluate(() => navigator.clipboard.readText()).catch(() => "")
  check(`${W} B1 link points at this order`, copied.endsWith(`/orders/${order.order_id}#replay`), copied.replace(BASE, ""))
  await page.goto(`${BASE}/orders/${order.order_id}`)
  await card.waitFor()
  await snap("b4-order-page", true)
  await noSideScroll("order page")

  // ---- B6 incognito + B7 save from the cart + B3 price promise: the cart sheet
  await call("POST", "/api/cart/items", { dish_id: safe[1].id, quantity: 1, replace_cart: true })
  await page.goto(`${BASE}/restaurants/R001`)
  await page.getByRole("button", { name: /^Cart, [1-9]/ }).first().click()
  const sheet = page.getByRole("dialog")
  await sheet.getByRole("switch", { name: /Incognito order/ }).check()
  await sheet.getByRole("button", { name: "Save cart as an eatlist" }).click()
  await sheet.getByLabel("Save this cart as").fill("Monday light lunch")
  await sheet.getByRole("button", { name: "Save", exact: true }).click()
  check(`${W} B7 cart saved as an eatlist`, await visible(sheet.getByText(/Saved as “Monday light lunch”/)))
  await snap("b6-b7-cart")
  check(`${W} B6 incognito is switched on for this order`, await sheet.getByRole("switch", { name: /Incognito order/ }).isChecked())
  // the cart changes behind the button (another tab, Genie, an app): the tap approved the old total, so nothing is placed
  await call("PATCH", `/api/cart/items/${safe[1].id}`, { quantity: 2 })
  await sheet.getByRole("button", { name: /^Place order/ }).click()
  const promise = sheet.getByRole("alert").filter({ hasText: "Nothing was placed" })
  check(`${W} B3 price promise: changed cart is refused`, await visible(promise), (await promise.innerText().catch(() => "")).slice(0, 90))
  // at quantity 2 the stepper's minus button reads "Remove one <dish>" (at 1 it reads "Remove <dish>")
  check(`${W} B3 the sheet now shows the changed cart`, await visible(sheet.getByRole("button", { name: /^Remove one / })), "quantity 2 on screen")
  await snap("b3-price-promise")
  const before = (await call("GET", "/api/orders")).data.length
  check(`${W} B3 no order was created`, before === 1, `${before} order(s)`)
  await sheet.getByRole("button", { name: /^Place order/ }).waitFor()
  const ackBox = sheet.locator('input[type="checkbox"]:not([role="switch"])')
  if (await ackBox.count()) await ackBox.first().check()  // two of them is above this account's Rs 500 budget: Twiggy asks again
  await sheet.getByRole("button", { name: /^Place order/ }).click()
  check(`${W} B6 incognito order placed on a fresh tap`, await visible(sheet.getByText("Track your order"), 15000))
  await page.keyboard.press("Escape")
  await page.goto(`${BASE}/profile?section=activity`)
  const log = page.getByRole("tabpanel").or(page.locator("main"))
  await page.getByRole("tab", { name: "Private (incognito)" }).click()
  check(`${W} B6 private view lists the incognito order`, await visible(log.getByText("Placed the order")))
  await snap("b6-private-activity")
  const mine = (await call("GET", "/api/orders")).data.length
  check(`${W} B6 incognito order kept out of normal history`, mine === 1, `${mine} in history`)

  // ---- B7 reorder from Favourites: refills the cart, then the usual preview
  await page.goto(`${BASE}/profile?section=favourites`)
  const fav = page.getByRole("listitem").filter({ hasText: "Monday light lunch" })
  check(`${W} B7 eatlist under Favourites`, await visible(fav))
  await fav.getByRole("button", { name: /Add to cart/ }).click()
  check(`${W} B7 reorder refills the cart`, await visible(page.getByRole("dialog").getByRole("button", { name: /^Place order/ })))
  await page.keyboard.press("Escape")

  // ---- B5 connected apps
  await page.goto(`${BASE}/profile?section=assistants`)
  await page.getByRole("button", { name: "Connect an app" }).click()
  await page.getByLabel("App name").fill("Cursor")
  await page.getByRole("checkbox", { name: /Order/ }).check()
  await page.getByRole("button", { name: "Create key" }).click()
  const keyEl = page.getByTestId("new-key")
  check(`${W} B5 key shown once`, await visible(keyEl))
  const key = (await keyEl.innerText()).trim()
  await snap("b5-new-key")
  await page.getByRole("button", { name: "Done" }).click()
  const r = await fetch(`${API}/api/restaurants/search`, { method: "POST", headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" }, body: JSON.stringify({ query: "dosa" }) })
  check(`${W} B5 the key works for the app`, r.status === 200)
  await page.reload()
  const row = page.getByRole("list", { name: "Connected apps" }).getByRole("listitem").filter({ hasText: "Cursor" })
  check(`${W} B5 app listed with scopes`, await visible(row.getByText("Can order")))
  check(`${W} B5 its own last action`, await visible(row.getByText(/Last: searched restaurants/)), (await row.innerText().catch(() => "")).split("\n").slice(-2).join(" | "))
  await snap("b5-connected-apps")
  await noSideScroll("connected apps")
  await page.goto(`${BASE}/notifications`)
  const alert = page.getByText(/Cursor connected with read \+ order access/)
  check(`${W} B5 security notification`, await visible(alert))
  await alert.first().click()
  await page.waitForURL(/section=assistants/, { timeout: 8000 }).catch(() => {})
  check(`${W} B5 notification opens connected apps`, /section=assistants/.test(page.url()), page.url().replace(BASE, ""))
  await page.getByRole("button", { name: "Revoke Cursor" }).click()
  const gone = await page.waitForFunction(() => ![...document.querySelectorAll('ul[aria-label="Connected apps"] li')].some((li) => li.textContent.includes("Cursor")),
                                          null, { timeout: 8000 }).then(() => true, () => false)
  check(`${W} B5 revoked in one tap`, gone && await visible(page.getByRole("heading", { name: "No connected apps" })))
  const after = await fetch(`${API}/api/restaurants/search`, { method: "POST", headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" }, body: JSON.stringify({ query: "dosa" }) })
  check(`${W} B5 the revoked key stops working`, after.status === 401, String(after.status))

  // ---- B7 through Genie (desktop panel, mock Genie): save, then reorder by name -> a preview, never an order
  if (width === 1440) {
    await call("DELETE", "/api/cart")
    await call("POST", "/api/cart/items", { dish_id: safe[2].id, quantity: 1 })
    await page.goto(`${BASE}/`)
    await page.getByRole("button", { name: "Genie", exact: true }).first().click()
    const genie = page.getByRole("region", { name: "Genie, your food assistant" })
    const say = async (text) => {
      await genie.getByLabel("Message Genie").fill(text)
      await genie.getByRole("button", { name: "Send" }).click()
      await page.waitForTimeout(400)
      await genie.locator(".animate-spin").first().waitFor({ state: "detached", timeout: 60_000 }).catch(() => {})
      await page.waitForTimeout(500)
    }
    await say("save this as Office dal day")
    check(`${W} B7 Genie saved the eatlist`, await visible(genie.getByText(/Saved as Office dal day/)))
    const lists = (await call("GET", "/api/eatlists")).data.map((e) => e.name)
    check(`${W} B7 saved on the server`, lists.includes("Office dal day"), lists.join(", "))
    await call("DELETE", "/api/cart")
    await say("order my office dal day eatlist")
    check(`${W} B7 Genie reorder ends at a preview`, await visible(genie.getByRole("button", { name: /Confirm and place/ }), 15000))
    await snap("b7-genie-eatlist")
    const count = (await call("GET", "/api/orders?include_incognito=true")).data.length
    check(`${W} B7 nothing placed without the yes`, count === 2, `${count} orders`)
  }
  await assertCleanCopy(page, `${W} last page`)
  await ctx.close()
}
await browser.close()
const passed = results.filter(Boolean).length
console.log(`batch B live: ${passed}/${results.length} checks passed; screenshots in docs/screenshots/phase45/batch-b/`)
process.exit(passed === results.length ? 0 : 1)

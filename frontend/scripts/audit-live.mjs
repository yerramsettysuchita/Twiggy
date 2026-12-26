// Owner audit (26 Dec 2026), the new screens in a real browser at 390 and 1440:
//   home: "Why Twiggy" line + 4 pillars that open their proof on /different; category tiles with real dish photos
//   search "dosa": Dishes and Restaurants tabs; "biryani" in Bengaluru (none in the dataset): honest not-found
//   menu: header card with the delivery fee, grouped sizes ("N sizes", "Customisable"), the size sheet, "Not for you"
//   cart (/cart): a kitchen request (spice + note), "Schedule for later" with server slots, one-tap place
//   order page: "Scheduled for ..." and the masked phone
// Screenshots: ../docs/screenshots/owner-audit/ (CHECK_OUT to write elsewhere). Never calls an LLM.
//   node scripts/audit-live.mjs [http://localhost:3100] [http://localhost:8100]
import { chromium } from "playwright-core"
import sharp from "sharp"
import { mkdirSync } from "node:fs"
import { apiAccount, assertCleanCopy, signInWith } from "./lib/account.mjs"

const BASE = process.argv[2] || "http://localhost:3100"
const API = process.argv[3] || "http://localhost:8100"
const OUT = process.env.CHECK_OUT || "../docs/screenshots/owner-audit"
mkdirSync(OUT, { recursive: true })
const results = []
const check = (name, ok, detail = "") => { results.push(!!ok); console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  (" + detail + ")" : ""}`) }
const visible = (loc, timeout = 10000) => loc.first().waitFor({ timeout }).then(() => true, () => false)

const browser = await chromium.launch({ channel: "chrome" })
for (const width of [390, 1440]) {
  const W = `@${width}`
  const ctx = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 900 }, deviceScaleFactor: width === 390 ? 2 : 1 })
  const token = await apiAccount(API, { diet: "veg", allergens: ["peanut"], city: "Bengaluru" })
  await signInWith(ctx, token)
  const page = await ctx.newPage()
  const snap = async (name, full = false) =>
    sharp(await page.screenshot({ fullPage: full })).png({ palette: true, quality: 90, effort: 8 }).toFile(`${OUT}/${name}-${width}.png`)

  // ---- home
  await page.goto(BASE + "/")
  await page.getByRole("heading", { name: "What's on your mind?" }).waitFor({ timeout: 20000 })
  const tiles = page.locator('[data-photo-kind="category"] img')
  await tiles.first().waitFor({ timeout: 15000 }).catch(() => {})
  check(`${W} category tiles show real dish photos`, await tiles.count() > 0, `${await tiles.count()} photo tiles`)
  await page.locator("#categories").scrollIntoViewIfNeeded()
  await snap("1-home-categories")
  const why = page.getByRole("heading", { name: "Other apps get you food fast. Twiggy gets you food you can trust." })
  check(`${W} "Why Twiggy" line on the home page`, await visible(why))
  const pillars = page.locator('section[aria-labelledby="why-twiggy"] a[href^="/different#"]')
  check(`${W} four pillars link to their proof`, await pillars.count() === 4, `${await pillars.count()} links`)
  await why.scrollIntoViewIfNeeded()
  await snap("2-home-why-twiggy")
  await pillars.first().click()
  await page.waitForURL(/\/different#bill/)
  check(`${W} "Honest bill" opens the bill proof`, await visible(page.getByRole("heading", { name: "An honest bill" })))

  // ---- search: dishes first
  await page.goto(BASE + "/restaurants?q=biryani")  // the dataset has no biryani in Bengaluru: an honest no-match
  check(`${W} "biryani" in Bengaluru: honest not-found`, await visible(page.getByText("We could not find “biryani” in Bengaluru.")))
  await snap("3a-search-biryani-none")
  await page.goto(BASE + "/restaurants?q=dosa")
  const dishesTab = page.getByRole("tab", { name: /^Dishes/ })
  check(`${W} search shows a Dishes tab`, await visible(dishesTab, 15000))
  check(`${W} and a Restaurants tab`, await visible(page.getByRole("tab", { name: /^Restaurants/ })))
  await snap("3-search-dosa")

  // ---- menu
  await page.goto(BASE + "/restaurants/R001")
  await page.locator("article").first().waitFor({ timeout: 15000 })
  check(`${W} menu header shows the delivery fee`, await visible(page.getByText(/₹\d+ delivery/)))
  const multi = page.locator("article").filter({ hasText: /\d sizes/ }).filter({ has: page.getByRole("button", { name: /^Add / }) })
  check(`${W} variants grouped into one item ("N sizes", "Customisable")`, await multi.count() > 0
        && await visible(multi.first().getByText("Customisable")), `${await multi.count()} grouped items`)
  const fold = page.locator("details").filter({ hasText: /Not for you/ })
  check(`${W} unsafe dishes sit in a collapsed "Not for you"`, await fold.count() > 0 && !(await fold.first().evaluate((d) => d.open)))
  await snap("4-menu")
  await multi.first().getByRole("button", { name: /^Add / }).click()
  const sheet = page.getByRole("dialog")
  const addItem = sheet.getByRole("button", { name: /^Add item · ₹/ })
  check(`${W} ADD on a grouped item opens the size sheet`, await visible(addItem) && await sheet.getByRole("radio").count() > 1,
        `${await sheet.getByRole("radio").count()} sizes`)
  await snap("5-size-sheet")
  await addItem.click()
  await sheet.waitFor({ state: "hidden", timeout: 10000 }).catch(() => {})

  // ---- cart: kitchen request, schedule, one tap
  await page.goto(BASE + "/cart")
  await page.getByText("How do you want to pay?").waitFor({ timeout: 15000 })
  await page.getByRole("button", { name: "Kitchen request" }).first().click()
  await page.getByRole("button", { name: "Milder" }).click()
  await page.getByLabel("Note for the kitchen (optional)").fill("less oil please")
  await page.getByRole("button", { name: "Save", exact: true }).click()
  check(`${W} kitchen request saved on the cart line`, await visible(page.getByText(/Milder · “less oil please”/)))
  await page.getByRole("button", { name: "Schedule for later" }).click()
  const slot = page.getByLabel("Delivery slot")
  check(`${W} "Schedule for later" lists server slots`, await visible(slot) && await slot.locator("option").count() > 0,
        `${await slot.locator("option").count()} slots, first ${await slot.locator("option").first().innerText().catch(() => "-")}`)
  const label = (await slot.locator("option").first().innerText().catch(() => "")).trim()
  await slot.scrollIntoViewIfNeeded()
  await snap("6-cart-schedule")
  await page.getByRole("button", { name: /^Place order · pay ₹\d+ on delivery/ }).click()
  check(`${W} one tap: "Order placed", scheduled`, await visible(page.getByText(/^Scheduled: arrives about \d\d:\d\d/), 20000))
  await snap("7-order-placed")
  await page.getByText("Track your order", { exact: true }).first().click()
  await page.waitForURL(/\/orders\//)
  const h1 = page.getByRole("heading", { level: 1 })
  check(`${W} order page says when it is scheduled`, await visible(page.getByText(/^Scheduled for /)) && (await h1.innerText()).includes(label.split(" ").pop()),
        (await h1.innerText()).slice(0, 80))
  check(`${W} order page lists the kitchen request`, await visible(page.getByText(/less oil please/)))
  const story = page.getByRole("region", { name: "How this order happened" })
  const storyText = await visible(story) ? await story.innerText() : ""
  const raw = storyText.match(/\b[a-z]+_[a-z_]+\b/g) ?? []
  check(`${W} "How this order happened" speaks plain words (no raw event names)`, !!storyText && raw.length === 0, raw.slice(0, 4).join(", "))
  // deep-tech 6: feedback triage. "Quality" is ticked but the words describe an allergy symptom: allergy wins
  await page.getByRole("button", { name: "Report a problem" }).click()
  await page.getByRole("radio", { name: "Quality" }).click()
  await page.getByLabel("Details (optional)").fill("my lips started swelling after eating")
  await page.getByRole("button", { name: "Send report" }).click()
  check(`${W} report triaged as an allergy concern, whole order owed back`,
        await visible(page.getByText(/^Logged as: Allergy concern\. Owed back by our rule: Rs \d+ \(allergy concern: the whole order\)/)))
  await page.reload()
  const reports = page.getByRole("region", { name: "Your reports" })
  check(`${W} "Your reports" lists it, flagged first, with the deciding words`,
        await visible(reports, 15000) && await visible(reports.getByText(/flagged first/)) && await visible(reports.getByText(/“swelling”/)))
  await snap("8-order-scheduled", true)
  await assertCleanCopy(page, `order ${W}`).then(() => check(`${W} clean copy`, true), (e) => check(`${W} clean copy`, false, e.message))

  // deep-tech 3: taste memory in the Food passport (switch + erase that asks once; the order itself stays)
  await page.goto(`${BASE}/profile?section=passport`)
  const memory = page.getByRole("region", { name: "Taste memory" })
  const remember = memory.getByRole("switch", { name: /Remember what I order/ })
  check(`${W} taste memory is on by default`, await visible(remember, 15000) && await remember.isChecked())
  await memory.getByRole("button", { name: "Erase taste memory" }).click()
  check(`${W} erase asks once before acting`, await visible(memory.getByRole("button", { name: "Yes, erase" })))
  await memory.getByRole("button", { name: "Yes, erase" }).click()
  check(`${W} erase reports what it forgot and keeps the orders`,
        await visible(memory.getByText(/1 past order forgotten\. .*Past orders stay in Your orders/)))
  await snap("9-taste-memory")
  await remember.click()
  await page.waitForTimeout(800)
  await page.reload()
  check(`${W} switching it off is saved`, await visible(remember, 15000) && !(await remember.isChecked()))
  await remember.click()  // leave the account as it was
  await page.waitForTimeout(800)
  await assertCleanCopy(page, `profile ${W}`).then(() => check(`${W} profile clean copy`, true), (e) => check(`${W} profile clean copy`, false, e.message))
  const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  check(`${W} no sideways scroll`, extra <= 1, `${extra}px`)
  await ctx.close()
}
await browser.close()
const passed = results.filter(Boolean).length
console.log(`\nowner audit live: ${passed}/${results.length} checks passed; screenshots in ${OUT}`)
process.exit(passed === results.length ? 0 : 1)

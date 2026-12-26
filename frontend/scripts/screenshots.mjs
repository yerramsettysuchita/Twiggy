// Screenshots of every page at 390 px (mobile) and 1440 px (desktop) into ../docs/screenshots/.
// Needs the backend on :8000 and `next start` on :3000. Uses the installed Chrome (playwright-core, no download).
//   node scripts/screenshots.mjs [http://localhost:3000] [output folder, default ../docs/screenshots] [API, default :8000]
// The flow is a real new account, signed up through the screens (the code comes from the dev mailbox):
// the 3 questions on "/" (vegetarian, allergic to peanuts, in Bengaluru), sign up, the email code, the delivery
// address, then the store. Genie is opened but never sent a message, so taking screenshots never calls an LLM.
// Every capture is also copy-checked: a screen that says "guest", "demo" or the old demo footer line fails the run.
import { chromium } from "playwright-core"
import { mkdirSync } from "node:fs"
import sharp from "sharp"
import { uiSignup, assertCleanCopy } from "./lib/account.mjs"

const BASE = process.argv[2] || "http://localhost:3000"
const OUT = process.argv[3] || "../docs/screenshots"
const API = process.argv[4] || "http://localhost:8000"
mkdirSync(OUT, { recursive: true })

const VIEWPORTS = [
  { name: "mobile", width: 390, height: 844, isMobile: true, deviceScaleFactor: 2 },
  { name: "desktop", width: 1440, height: 900, isMobile: false, deviceScaleFactor: 1 },
]

const browser = await chromium.launch({ channel: "chrome" })
const shots = []
const rsLeaks = []
const copyFails = []

async function settle(page) {
  await page.waitForLoadState("networkidle").catch(() => {})
  await page.waitForTimeout(600) // images decode, skeletons swap
}

async function snap(page, vp, name, fullPage = false) {
  const file = `${OUT}/${vp.name}-${name}.png`
  if (fullPage) {
    // Photos are loading="lazy": walk down the page so every one below the fold loads before the capture.
    await page.evaluate(async () => {
      for (let y = 0; y < document.body.scrollHeight; y += window.innerHeight / 2) {
        window.scrollTo(0, y)
        await new Promise((r) => setTimeout(r, 120))
      }
      window.scrollTo(0, 0)
    })
    await page.waitForFunction(() => [...document.images].every((i) => i.complete), null, { timeout: 8000 }).catch(() => {})
    await page.waitForTimeout(300)
  }
  // The web app shows ₹ only ("Rs" stays in MCP/agent text). Any "Rs 120" on screen is a missed inr() call.
  const rs = await page.evaluate(() => document.body.innerText.match(/\b(?:Rs\.?|INR)\s?\d[^\n]{0,40}/g) ?? [])
  if (rs.length) rsLeaks.push(`${vp.name}-${name}: ${rs.join(" | ")}`)
  await assertCleanCopy(page, `${vp.name}-${name}`).catch((e) => copyFails.push(e.message))
  const wide = await page.evaluate(() => document.documentElement.scrollWidth)
  if (wide > vp.width + 1) copyFails.push(`${vp.name}-${name}: the page is ${wide}px wide (sideways scroll)`)
  const png = await page.screenshot({ fullPage })
  await sharp(png).png({ palette: true, quality: 90, effort: 8 }).toFile(file) // ~4x smaller, same look
  shots.push(file)
}

for (const vp of VIEWPORTS) {
  const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height }, isMobile: vp.isMobile,
                                         hasTouch: vp.isMobile, deviceScaleFactor: vp.deviceScaleFactor })
  const page = await ctx.newPage()

  await page.goto(BASE + "/")
  await settle(page)
  await snap(page, vp, "01-first-page-full", true)
  await uiSignup(page, BASE, API, { diet: "veg", allergens: ["peanut"], city: "Bengaluru", start: false,
                                    onStep: async (step) => { await page.waitForTimeout(300); await snap(page, vp, `01-${step}`) } })
  await page.getByRole("heading", { name: "What's on your mind?" }).waitFor()
  await page.getByText("North Indian", { exact: true }).first().waitFor() // cuisine circles loaded, not skeletons
  await settle(page)
  await snap(page, vp, "02-home")
  await snap(page, vp, "02-home-full", true)

  await page.getByRole("button", { name: /change delivery address/i }).click()
  await page.getByText("Deliver to").waitFor()
  await settle(page)
  await snap(page, vp, "03-address-picker")
  await page.keyboard.press("Escape")

  await page.goto(BASE + "/restaurants")
  await settle(page)
  await snap(page, vp, "04-listing")
  await page.goto(BASE + "/restaurants?cuisine=Biryani") // no Biryani restaurant is open in Bengaluru
  await settle(page)
  await snap(page, vp, "04-listing-no-match")
  await page.goto(BASE + "/restaurants")
  await settle(page)
  await page.getByRole("button", { name: "Under ₹300 delivered" }).click()
  await settle(page)
  await snap(page, vp, "04-listing-under-300")

  await page.goto(BASE + "/restaurants/R007") // a restaurant whose description carries injected instructions
  await settle(page)
  await snap(page, vp, "05-restaurant-untrusted-description")

  await page.goto(BASE + "/restaurants/R001")
  await settle(page)
  await snap(page, vp, "06-restaurant-menu")
  await page.locator("article[aria-label*='not safe for you']").first().scrollIntoViewIfNeeded().catch(() => {})
  await page.waitForTimeout(300)
  await snap(page, vp, "07-restaurant-unsafe-greyed")
  await page.getByRole("button", { name: /^Add / }).first().click()
  await page.getByRole("button", { name: /View cart/ }).waitFor()
  await page.waitForTimeout(400)
  await snap(page, vp, "08-sticky-cart-bar")

  await page.getByRole("button", { name: /View cart/ }).click()
  await page.getByRole("button", { name: /^Place order/ }).waitFor()  // one-tap checkout: the honest bill is on the cart
  await page.waitForTimeout(400)
  await snap(page, vp, "09-cart-sheet")
  await page.getByText("How do you want to pay?").scrollIntoViewIfNeeded()
  await page.waitForTimeout(400)
  await snap(page, vp, "10-honest-bill")
  await page.keyboard.press("Escape")

  await page.goto(BASE + "/")
  await settle(page)
  if (vp.isMobile) await page.getByRole("navigation", { name: "Main" }).getByRole("button", { name: "Genie" }).click()
  else await page.getByRole("button", { name: "Genie" }).first().click()
  await page.getByText("What are you hungry for?").waitFor()
  await snap(page, vp, "11-genie-panel")

  await page.goto(BASE + "/profile?section=passport")
  await page.getByText("Food Safety Passport").waitFor()
  await settle(page)
  await snap(page, vp, "12-profile-passport", true)

  await ctx.close()
  // the sign-in pages as a signed-out visitor sees them (a signed-in one is sent on to the store)
  const out = await browser.newContext({ viewport: { width: vp.width, height: vp.height }, isMobile: vp.isMobile,
                                         hasTouch: vp.isMobile, deviceScaleFactor: vp.deviceScaleFactor })
  const anon = await out.newPage()
  for (const [path, name] of [["/login", "13-login"], ["/signup", "14-signup"], ["/offline.html", "15-offline"], ["/terms", "16-terms-public"],
                              ["/about", "17-about-get-app"], ["/credits", "18-credits"]]) {
    await anon.goto(BASE + path)
    await settle(anon)
    await snap(anon, vp, name, path === "/login")
  }
  await out.close()
}

await browser.close()
console.log(`${shots.length} screenshots:`)
for (const s of shots) console.log(" ", s)
if (rsLeaks.length) {
  console.log(`"Rs" shown on screen (should be ₹) in ${rsLeaks.length} shot(s):`)
  for (const l of rsLeaks) console.log(" ", l)
  process.exitCode = 1
} else {
  console.log('No "Rs"/"INR" amounts on any captured screen.')
}
if (copyFails.length) {
  console.log(`Banned copy or sideways scroll on ${copyFails.length} screen(s):`)
  for (const l of copyFails) console.log(" ", l)
  process.exitCode = 1
} else {
  console.log('No "guest", "demo" or old footer line on any captured screen.')
}

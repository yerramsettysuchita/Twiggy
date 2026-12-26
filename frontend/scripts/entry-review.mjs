// Review material for the entry flow (25 Dec 2026), at 390 and 1440 px, into ../docs/screenshots/entry-flow/:
//   new user:       "/" steps 1-3 -> sign up -> email code -> location explanation -> GPS allowed, the pin -> home
//                   with the first name and "Home · ETA" -> profile with the address -> first order -> the push
//                   question once -> the welcome note in the bell
//   returning user: "/" with different answers -> log in -> "Which passport?" -> home (the saved passport kept)
//   paths:          location denied (search instead), outside our cities (Kolkata), protected pages and APIs
//                   without a user, the eval token, a second address from the profile
//   code screens:   (owner's 25 Dec phone test) a normal number is saved "not verified" with no code screen; only the
//                   judges' test number reaches a code screen, with its fixed code; every code screen says where the
//                   code went, "Resend code" waits 30 s, "Wrong ...? Change it" works, and the dev outbox link shows
//                   in local development. Screenshots of these at 390 and 1440 go to ../docs/screenshots/phone-fix/.
// Videos (WebM): new-user-<vp>.webm and returning-user-<vp>.webm. Every captured screen is copy-checked (no "guest",
// no "demo"). Never calls an LLM or a real geocoder (start the backend with NOMINATIM_USER_AGENT="") or a push
// service (Notification.requestPermission is replaced by a counter that answers "denied").
//   node scripts/entry-review.mjs [http://localhost:3100] [http://localhost:8100] [out]
import { chromium } from "playwright-core"
import { mkdirSync, renameSync } from "node:fs"
import sharp from "sharp"
import { assertCleanCopy, freshEmail, freshPhone, mailboxCode, onboard, PASSWORD } from "./lib/account.mjs"

const BASE = process.argv[2] || "http://localhost:3100"
const API = process.argv[3] || "http://localhost:8100"
const OUT = process.argv[4] || "../docs/screenshots/entry-flow"
const VID = `${OUT}/videos`
mkdirSync(VID, { recursive: true })
const browser = await chromium.launch({ channel: "chrome" })
const VPS = {
  mobile: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 },
  desktop: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 },
}
const CUBBON = { latitude: 12.9763, longitude: 77.5929 } // Bengaluru, inside the delivery area
const KOLKATA = { latitude: 22.5726, longitude: 88.3639 } // not one of our 6 cities
const files = []
const results = []
const check = (name, ok, detail = "") => {
  results.push(!!ok)
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  (" + detail + ")" : ""}`)
}
async function snap(page, name, fullPage = false, dir = OUT) {
  await page.waitForTimeout(450)
  const file = `${dir}/${name}.png`
  await sharp(await page.screenshot({ fullPage })).png({ palette: true, quality: 90, effort: 8 }).toFile(file)
  files.push(file)
  await assertCleanCopy(page, name).then(() => {}, (e) => check(`clean copy on ${name}`, false, e.message))
  // nothing wider than the screen (on a phone that zooms the whole page out)
  const wide = await page.evaluate(() => {
    const clipped = (e) => { for (let a = e.parentElement; a; a = a.parentElement) if (/auto|scroll|hidden|clip/.test(getComputedStyle(a).overflowX)) return true; return false }
    const w = document.documentElement.clientWidth
    const culprit = [...document.querySelectorAll("body *")].find((e) => e.getBoundingClientRect().right > w + 1 && !clipped(e))
    return { width: document.documentElement.scrollWidth, culprit: culprit && `${culprit.tagName}.${String(culprit.className).slice(0, 80)} "${(culprit.textContent ?? "").slice(0, 40)}"` }
  })
  if (wide.width > page.viewportSize().width + 1) check(`no sideways scroll on ${name}`, false, `${wide.width}px wide: ${wide.culprit}`)
}
const slow = (page, ms = 600) => page.waitForTimeout(ms) // so the videos can be followed

/** A context; `geo` grants geolocation at that point, `deny` leaves it blocked. The push counter survives reloads. */
async function context(vp, { geo = null, video = false } = {}) {
  const ctx = await browser.newContext({ ...VPS[vp], ...(geo ? { geolocation: geo, permissions: ["geolocation"] } : {}),
                                         ...(video ? { recordVideo: { dir: VID, size: VPS[vp].viewport } } : {}) })
  await ctx.addInitScript(() => {
    if (typeof Notification === "undefined") return
    Notification.requestPermission = async () => {
      localStorage.setItem("pushAsks", String(Number(localStorage.getItem("pushAsks") ?? 0) + 1))
      return "denied"
    }
  })
  return ctx
}
async function finishVideo(ctx, page, name) {
  const v = page.video()
  await ctx.close()
  renameSync(await v.path(), `${VID}/${name}.webm`)
  files.push(`${VID}/${name}.webm`)
}
const tokenOf = (page) => page.evaluate(() => localStorage.getItem("twiggy.token"))
async function call(token, path, body) {
  const h = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }
  const r = await fetch(API + path, body === undefined ? { headers: h } : { method: "POST", headers: h, body: JSON.stringify(body) })
  return { status: r.status, data: await r.json().catch(() => null) }
}
async function placeOrder(token) {
  const menu = (await call(token, "/api/restaurants/R001/menu")).data
  const dish = menu.categories.flatMap((c) => c.dishes).find((d) => d.safe)
  await call(token, "/api/cart/items", { dish_id: dish.id, quantity: 1, replace_cart: true })
  const pv = (await call(token, "/api/orders/preview", {})).data
  return (await call(token, "/api/orders", { confirmation_id: pv.confirmation_id, acknowledge_high_value: true })).data.order_id
}

const people = {}

// ---------- 1. the new user (recorded) ----------
for (const vp of ["mobile", "desktop"]) {
  const ctx = await context(vp, { geo: CUBBON, video: true })
  const page = await ctx.newPage()
  const email = freshEmail(`new-${vp}`)
  const name = vp === "mobile" ? "Asha Rao" : "Kabir Mehta"
  people[vp] = { email, name }

  await page.goto(BASE + "/", { waitUntil: "networkidle" })
  await slow(page)
  await onboard(page, { diet: "veg", allergens: ["peanut", "dairy"], city: "Bengaluru",
                        onStep: async (s) => { await slow(page, 300); await snap(page, `${vp}-${s.replace("onboarding-", "0")}-onboarding`) } })
  await page.waitForURL(/\/signup/)
  await page.getByLabel("Name").waitFor()
  check(`${vp}: the 3 questions come first, then sign up`, new URL(page.url()).pathname === "/signup")
  check(`${vp}: sign up shows the held answers`, await page.getByText(/Your answers/).count() > 0)
  await page.getByLabel("Name").pressSequentially(name, { delay: 40 })
  await page.getByLabel("Email").fill(email)
  await page.getByLabel("Mobile number").fill(freshPhone())
  await page.getByLabel("Password").fill(PASSWORD)
  await snap(page, `${vp}-04-signup`)
  await page.getByRole("button", { name: "Create account" }).click()
  await page.waitForURL(/\/verify/)
  await page.getByLabel("6 digit code").fill(await mailboxCode(API, email))
  await snap(page, `${vp}-05-verify`)
  await page.getByRole("button", { name: "Verify email" }).click()
  await page.waitForURL(/\/location/)
  await page.getByRole("button", { name: "Use my current location" }).waitFor()
  check(`${vp}: the location step explains why first`,
        await page.getByText("We use your location only to show delivery times and send the rider to the right place").count() > 0)
  await snap(page, `${vp}-06-location-ask`)
  await slow(page)
  await page.getByRole("button", { name: "Use my current location" }).click()
  await page.getByRole("heading", { name: "Confirm your address" }).waitFor()
  await page.locator(".leaflet-marker-icon").first().waitFor()
  // wait for what is checked (the reverse geocoder fills the street), not a fixed time: a cold server can be slower
  await page.waitForFunction(() => (document.querySelector("#street")?.value ?? "").length > 2, null, { timeout: 15000 }).catch(() => {})
  const street = await page.getByLabel("Street and area").inputValue()
  check(`${vp}: GPS allowed: the pin and a prefilled street (our reverse geocoder)`, street.length > 2, street)
  check(`${vp}: map attribution shown`, await page.getByText(/OpenStreetMap/).count() > 0)
  await page.getByLabel("Flat / house no.").pressSequentially("4B", { delay: 60 })
  if (!(await page.getByLabel("Pincode").inputValue())) await page.getByLabel("Pincode").fill("560001")
  await snap(page, `${vp}-07-location-pin`)
  await page.getByRole("button", { name: "Save address" }).click()
  await page.getByRole("heading", { name: "What's on your mind?" }).waitFor()
  await page.waitForLoadState("networkidle").catch(() => {})
  await slow(page, 900)
  const first = name.split(" ")[0]
  // the header: "Home" and the area on one line, the first name on the profile menu; the delivery time is on the
  // restaurant cards (round 2: the ETA left the header)
  await page.getByRole("banner").getByRole("button", { name: new RegExp(`^(Account, )?${first}$`) }).first().waitFor({ timeout: 10000 }).catch(() => {})
  await page.locator("main").getByText(/\d+\s*[-–]\s*\d+ min/).first().waitFor({ timeout: 10000 }).catch(() => {})
  const profileItem = await page.getByRole("banner").getByRole("button", { name: new RegExp(`^(Account, )?${first}$`) }).count()
  // textContent, not innerText: the visually hidden comma would break the line in innerText
  const header = (await page.getByRole("banner").textContent()).replace(/\s+/g, " ")
  const cardEta = await page.locator("main").getByText(/\d+\s*[-–]\s*\d+ min/).first().isVisible().catch(() => false)
  const where = /Home,?\s*[^,]+, Bengaluru/.test(header), noEta = !/\d+\s*[-–]\s*\d+ min/.test(header)
  check(`${vp}: home shows the first name, "Home" with the area, and delivery times on the cards`,
        profileItem > 0 && where && noEta && cardEta,
        `name ${profileItem > 0}, "Home, area, Bengaluru" ${where}, no ETA in header ${noEta}, ETA on a card ${cardEta}`)
  await snap(page, `${vp}-08-home-first`)
  const token = await tokenOf(page)
  const me = (await call(token, "/api/me")).data
  check(`${vp}: answers saved to the account, GPS address is the default`,
        me.diet === "veg" && me.allergens.includes("peanut") && me.addresses.length === 1 && me.addresses[0].source === "gps"
        && me.default_address_id === me.addresses[0].id, `${me.addresses[0]?.one_line}`)
  people[vp].token = token

  await page.goto(BASE + "/profile")
  await page.getByText(/Member since/).waitFor()
  const accountOk = await page.getByRole("heading", { level: 1, name }).count() > 0 && await page.getByText(email).count() > 0
        && await page.getByRole("button", { name: "Log out" }).count() > 0
        && await page.getByRole("navigation", { name: "Account" }).getByRole("link").count() === 8
  await page.goto(BASE + "/profile?section=passport")
  await page.getByText("Food Safety Passport").waitFor()
  check(`${vp}: profile: name, email, member since, the 8 account sections, passport, Log out`, accountOk)
  await slow(page)
  await snap(page, `${vp}-09-profile`, true)

  // first order -> the push question once
  const oid = await placeOrder(token)
  await page.goto(BASE + `/orders/${oid}`)
  await page.getByRole("heading", { name: "Get order updates on this device?" }).waitFor({ timeout: 10_000 })
  check(`${vp}: after the first order our own soft question appears`, true)
  await snap(page, `${vp}-10-push-question`)
  await page.getByRole("button", { name: "Turn on" }).click()
  for (let i = 0; i < 40; i++) {  // up to 10 s: the answer must be saved before the reload checks it is remembered
    if ((await call(token, "/api/me/notification-prefs")).data?.push_prompt === "accepted") break
    await page.waitForTimeout(250)
  }
  await page.reload()
  await page.waitForLoadState("networkidle").catch(() => {})
  await page.waitForTimeout(800)
  const again1 = await page.getByRole("heading", { name: "Get order updates on this device?" }).count()
  const oid2 = await placeOrder(token)
  await page.goto(BASE + `/orders/${oid2}`)
  await page.waitForLoadState("networkidle").catch(() => {})
  await page.waitForTimeout(1200)
  const again2 = await page.getByRole("heading", { name: "Get order updates on this device?" }).count()
  const asks = Number(await page.evaluate(() => localStorage.getItem("pushAsks") ?? 0))
  check(`${vp}: browser permission asked at most once, never again on reload or a second order`,
        asks <= 1 && again1 === 0 && again2 === 0, `browser asked ${asks} time(s), shown again ${again1 + again2}`)
  const prefs = (await call(token, "/api/me/notification-prefs")).data
  check(`${vp}: the answer is remembered on the server`, prefs.push_prompt === "accepted" && prefs.ask_push === false, prefs.push_prompt)

  await page.goto(BASE + "/notifications")
  await page.getByRole("heading", { name: "Notifications" }).waitFor()
  await page.getByText(new RegExp(`Welcome to Twiggy, ${first}`)).first().waitFor()
  await slow(page)
  await snap(page, `${vp}-11-notifications-welcome`)
  await finishVideo(ctx, page, `new-user-${vp}`)
}

// ---------- 2. the returning user (recorded): different answers, log in, the passport question ----------
for (const vp of ["mobile", "desktop"]) {
  const { email } = people[vp]
  const ctx = await context(vp, { video: true })
  const page = await ctx.newPage()
  await page.goto(BASE + "/", { waitUntil: "networkidle" })
  await slow(page)
  await onboard(page, { diet: "jain", allergens: [], city: "Mumbai" })
  await page.waitForURL(/\/signup/)
  await page.getByRole("link", { name: "Log in" }).first().click()
  await page.waitForURL(/\/login/)
  await page.getByLabel("Email").fill(email)
  await page.getByLabel("Password").fill(PASSWORD)
  await snap(page, `${vp}-12-login`)
  await page.getByRole("button", { name: "Log in", exact: true }).click()
  await page.waitForURL(/\/passport/)
  await page.getByRole("button", { name: "Keep my saved passport" }).waitFor()
  check(`${vp}: different answers on log in: asked, never overwritten`, true)
  const before = (await call(await tokenOf(page), "/api/me")).data
  check(`${vp}: nothing changed before the answer`, before.diet === "veg" && before.city === "Bengaluru", `${before.diet}, ${before.city}`)
  await slow(page, 900)
  await snap(page, `${vp}-13-passport-question`)
  await page.getByRole("button", { name: "Keep my saved passport" }).click()
  await page.getByRole("heading", { name: "What's on your mind?" }).waitFor()
  await page.waitForLoadState("networkidle").catch(() => {})
  await slow(page, 900)
  const after = (await call(await tokenOf(page), "/api/me")).data
  check(`${vp}: "Keep my saved passport" keeps veg, peanut and dairy, Bengaluru`,
        after.diet === "veg" && after.allergens.includes("dairy") && after.city === "Bengaluru")
  await snap(page, `${vp}-14-home-returning`)
  let inbox = (await call(await tokenOf(page), "/api/notifications")).data
  for (let i = 0; i < 20 && !inbox.items.some((n) => n.type === "welcome"); i++) {
    await page.waitForTimeout(250)
    inbox = (await call(await tokenOf(page), "/api/notifications")).data
  }
  check(`${vp}: one welcome note after logging in again`, inbox.items.filter((n) => n.type === "welcome").length === 1)
  // a returning, signed-in user skips the questions
  await page.goto(BASE + "/")
  await page.getByRole("heading", { name: "What's on your mind?" }).waitFor()
  check(`${vp}: signed in, "/" is home (no questions)`, await page.getByRole("button", { name: "Vegetarian", exact: true }).count() === 0)
  // log out -> the first page
  await page.goto(BASE + "/profile")
  await page.getByRole("button", { name: "Log out" }).click()
  await page.getByRole("button", { name: "Vegetarian", exact: true }).waitFor()
  check(`${vp}: Log out returns to the first page`, new URL(page.url()).pathname === "/" && !(await tokenOf(page)))
  await slow(page)
  await finishVideo(ctx, page, `returning-user-${vp}`)
}

// ---------- 3. other paths: location denied, outside our cities, a second address ----------
async function toLocation(page, city = "Bengaluru") {
  const email = freshEmail("path")
  await page.goto(BASE + "/")
  await onboard(page, { diet: "veg", allergens: [], city })
  await page.getByLabel("Name").fill("Meera Iyer")
  await page.getByLabel("Email").fill(email)
  await page.getByLabel("Password").fill(PASSWORD)
  await page.getByLabel("Mobile number").fill(freshPhone())
  await page.getByRole("button", { name: "Create account" }).click()
  await page.waitForURL(/\/verify/)
  await page.getByLabel("6 digit code").fill(await mailboxCode(API, email))
  await page.getByRole("button", { name: "Verify email" }).click()
  await page.waitForURL(/\/location/)
  await page.getByRole("button", { name: "Use my current location" }).waitFor()
}
for (const vp of ["mobile", "desktop"]) {
  { // denied: never blocked, search instead
    const ctx = await context(vp) // no geolocation permission: the browser answers "denied"
    const page = await ctx.newPage()
    await toLocation(page)
    await page.getByRole("button", { name: "Use my current location" }).click()
    await page.getByText(/Location is off for Twiggy|could not get your location/).waitFor()
    await page.getByLabel("Search for your address").fill("MG Road")
    await page.getByRole("button", { name: "Search", exact: true }).click()
    await page.locator("ul button").first().waitFor()
    await snap(page, `${vp}-15-location-denied-search`)
    check(`${vp}: location denied: a clear note and the search, never blocked`, true)
    await page.locator("ul button").first().click()
    await page.getByRole("heading", { name: "Confirm your address" }).waitFor()
    await page.getByLabel("Flat / house no.").fill("7")
    if (!(await page.getByLabel("Street and area").inputValue())) await page.getByLabel("Street and area").fill("MG Road")
    if (!(await page.getByLabel("Pincode").inputValue())) await page.getByLabel("Pincode").fill("560001")
    await page.getByRole("button", { name: "Save address" }).click()
    await page.getByRole("heading", { name: "What's on your mind?" }).waitFor()
    check(`${vp}: denied path ends at home with a searched address`, true)
    // a second address from the profile (Work), then the list
    await page.goto(BASE + "/profile?section=addresses")
    await page.locator('a[href^="/location?mode=add"]').first().click()
    await page.waitForURL(/\/location\?mode=add/)
    await page.getByRole("button", { name: "Pick on the map" }).click()
    await page.getByRole("heading", { name: "Confirm your address" }).waitFor()
    await page.getByLabel("Flat / house no.").fill("Floor 3")
    if (!(await page.getByLabel("Street and area").inputValue())) await page.getByLabel("Street and area").fill("Kasturba Road")
    if (!(await page.getByLabel("Pincode").inputValue())) await page.getByLabel("Pincode").fill("560001")
    await page.getByRole("button", { name: "Work", exact: true }).click()
    await snap(page, `${vp}-16-add-work-address`)
    await page.getByRole("button", { name: "Save address" }).click()
    await page.waitForURL(/\/profile\?section=addresses/)
    await page.getByRole("heading", { name: "Addresses" }).waitFor()
    await page.waitForLoadState("networkidle").catch(() => {})
    let me = (await call(await tokenOf(page), "/api/me")).data
    check(`${vp}: two saved addresses; "Deliver here from now on" (ticked) made Work the default`, me.addresses.length === 2
          && me.addresses.find((a) => a.id === me.default_address_id)?.label === "work")
    await page.getByRole("button", { name: /^Deliver here\W+Home$/ }).click()
    await page.getByRole("button", { name: /^Deliver here\W+Work$/ }).waitFor()
    me = (await call(await tokenOf(page), "/api/me")).data
    const def = me.addresses.find((a) => a.id === me.default_address_id)?.label
    // the address button's own text: the whole banner's textContent runs "Skip to content" into "Home"
    const banner = (await page.getByRole("banner").getByRole("button", { name: /change delivery address/ }).first().textContent()).replace(/\s+/g, " ")
    check(`${vp}: "Deliver here" sets Home back as the default, the header follows`,
          def === "home" && /\bHome\b/.test(banner) && !/\bWork\b/.test(banner), `default ${def}; header: ${banner.slice(0, 160)}`)
    await page.getByRole("heading", { name: "Addresses" }).scrollIntoViewIfNeeded().catch(() => {})
    await snap(page, `${vp}-17-profile-two-addresses`)
    await ctx.close()
  }
  { // outside our cities
    const ctx = await context(vp, { geo: KOLKATA })
    const page = await ctx.newPage()
    await toLocation(page)
    await page.getByRole("button", { name: "Use my current location" }).click()
    await page.getByRole("heading", { name: "We don’t deliver here yet" }).waitFor()
    await snap(page, `${vp}-18-outside-our-cities`)
    const why = await page.locator("#outside-title + p").innerText()
    check(`${vp}: Kolkata: said honestly, with our cities to pick`, await page.getByRole("button", { name: "Pune", exact: true }).count() > 0
          && /^This spot is \d+ km from the nearest city we serve \(Hyderabad\)/.test(why), why.slice(0, 70))
    await page.getByRole("button", { name: "Bengaluru", exact: true }).click()
    await page.getByText(/Delivering in Bengaluru/).waitFor()
    check(`${vp}: picking a supported city moves the pin there`, true)
    await ctx.close()
  }
}

// ---------- 4. protected pages and APIs, the eval token ----------
{
  const ctx = await context("desktop")
  const page = await ctx.newPage()
  for (const path of ["/restaurants", "/profile", "/orders/TW-0001", "/location", "/notifications", "/passport"]) {
    await page.goto(BASE + path)
    await page.waitForURL(/\/login/)
    check(`signed out ${path} -> log in`, new URL(page.url()).pathname === "/login", page.url().replace(BASE, ""))
  }
  for (const path of ["/api/me", "/api/restaurants?city=Bengaluru", "/api/cart", "/api/me/addresses", "/api/geo/search?q=MG"]) {
    const r = await fetch(API + path)
    check(`no user: ${path} -> 401`, r.status === 401, String(r.status))
  }
  const guest = await fetch(API + "/api/auth/guest", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
  check("no guest sessions: POST /api/auth/guest is gone", guest.status === 404 || guest.status === 410, String(guest.status))
  const ev = await (await fetch(API + "/api/eval/token", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ diet: "veg", allergens: ["peanut"], city: "Bengaluru", budget: 500 }) })).json()
  const rs = await call(ev.token, "/api/restaurants?city=Bengaluru")
  check("eval token unchanged: no email, no address, REST works", !!ev.token && rs.status === 200, `HTTP ${rs.status}`)
  await ctx.close()
}

// ---------- 5. phone numbers and code screens (owner's 25 Dec test: a code that never arrived, no resend) ----------
const FIX = new URL("../../docs/screenshots/phone-fix", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1")
mkdirSync(FIX, { recursive: true })
for (const vp of ["mobile", "desktop"]) {
  const w = VPS[vp].viewport.width
  const fix = (page, name) => snap(page, `${name}-${w}`, false, FIX)

  // a) sign up with a normal number: email code screen (where it went, change it, resend, dev outbox), no phone code
  {
    const ctx = await context(vp)
    const page = await ctx.newPage()
    await page.clock.install()
    await page.goto(BASE + "/", { waitUntil: "networkidle" })
    await onboard(page, { diet: "veg", allergens: [], city: "Bengaluru" })
    await page.waitForURL(/\/signup/)
    const typo = freshEmail("typo")
    await page.getByLabel("Name").fill("Code Check")
    await page.getByLabel("Email").fill(typo)
    await page.getByLabel("Mobile number").fill(freshPhone())
    await page.getByLabel("Password").fill(PASSWORD)
    await page.getByRole("button", { name: "Create account" }).click()
    await page.waitForURL(/\/verify/)
    const where = page.getByRole("status").filter({ hasText: typo }).filter({ hasText: "dev outbox" })
    check(`${vp}: email code screen says where the code went (the dev outbox, locally)`,
          await where.first().waitFor({ timeout: 10000 }).then(() => true, () => false), (await where.first().innerText().catch(() => "")).slice(0, 70))
    const resend = page.getByRole("button", { name: /^Resend code/ })
    check(`${vp}: resend waits 30 s`, /Resend code in/.test(await resend.innerText()) && await resend.isDisabled(), (await resend.innerText()).replace(/\s+/g, " "))
    const outbox = page.getByRole("link", { name: /Open dev outbox/ })
    check(`${vp}: dev outbox link (local development)`, (await outbox.getAttribute("href")) === `/dev/mailbox?email=${encodeURIComponent(typo)}`)
    await fix(page, "1-email-code")
    await page.clock.runFor(31_000)
    check(`${vp}: resend opens after 30 s`, await resend.isEnabled() && (await resend.innerText()).trim() === "Resend code")
    // wrong email: change it, the new address gets the code
    await page.getByRole("button", { name: "Change it" }).click()
    const right = freshEmail("right")
    await page.getByLabel("Your email").fill(right)
    await fix(page, "2-change-email")
    await page.getByRole("button", { name: "Send the code here" }).click()
    check(`${vp}: changed email: the screen names the new address`, await page.getByRole("status").filter({ hasText: right }).first()
          .waitFor({ timeout: 10000 }).then(() => true, () => false))
    await page.getByLabel("6 digit code").fill(await mailboxCode(API, right))
    await page.getByRole("button", { name: "Verify email" }).click()
    await page.waitForURL(/\/location/, { timeout: 15000 }).catch(() => {})
    check(`${vp}: verified with the new email, on to the address (no phone code screen)`, new URL(page.url()).pathname === "/location", page.url().replace(BASE, ""))
    await ctx.close()
  }

  // b) an older account adds a normal number: saved not verified, one line, change it, continue
  {
    const email = freshEmail("nophone")
    const { apiAccount } = await import("./lib/account.mjs")
    await apiAccount(API, { email, phone: null })
    const ctx = await context(vp)
    const page = await ctx.newPage()
    await page.goto(BASE + "/login")
    await page.getByLabel("Email").fill(email)
    await page.getByLabel("Password").fill(PASSWORD)
    await page.getByRole("button", { name: "Log in", exact: true }).click()
    await page.waitForURL(/\/phone/, { timeout: 15000 })
    await page.getByLabel("Mobile number").fill(freshPhone())
    await page.getByRole("button", { name: "Save number" }).click()
    // round 3: a short chip; the reason opens on tap
    const nv = page.getByRole("button", { name: /^Not verified · SMS codes coming soon/ })
    const chipShown = await nv.waitFor({ timeout: 10000 }).then(() => true, () => false)
    if (chipShown) await nv.click()
    check(`${vp}: normal number: saved not verified, short chip, reason on tap`,
          chipShown && await page.getByText("We can't text codes yet, so your number is saved but not verified. Your delivery partner will still see it.").first().waitFor({ timeout: 5000 }).then(() => true, () => false))
    check(`${vp}: normal number: no code screen`, (await page.getByLabel("6 digit code").count()) === 0)
    await fix(page, "3-phone-saved")
    await page.getByRole("button", { name: "Change it" }).click()
    const again = freshPhone()
    await page.getByLabel("Mobile number").fill(again)
    await page.getByRole("button", { name: "Save number" }).click()
    check(`${vp}: change number: the new one is saved`, await page.getByText(`+91 ${again.slice(0, 5)} ${again.slice(5)}`).first().waitFor({ timeout: 10000 }).then(() => true, () => false))
    await page.getByRole("button", { name: "Continue" }).click()
    await page.waitForURL((u) => u.pathname !== "/phone", { timeout: 15000 }).catch(() => {})
    check(`${vp}: the flow goes on`, new URL(page.url()).pathname !== "/phone", page.url().replace(BASE, ""))
    await ctx.close()
  }

  // c) the judges' test number: the only phone code screen, its fixed code; change number; resend; a normal number is told
  {
    const ctx = await context(vp)
    const page = await ctx.newPage()
    await page.clock.install()
    await page.goto(BASE + "/login")
    await page.getByRole("button", { name: "Sign in with your phone" }).click()
    await page.getByLabel("Mobile number").fill(freshPhone())
    await page.getByRole("button", { name: "Get a code" }).click()
    check(`${vp}: normal number at phone sign-in: texting is off, no code screen`,
          await page.getByText(/We can't text codes yet, so signing in by phone works only with the judges' test number/).first().waitFor({ timeout: 10000 }).then(() => true, () => false)
          && (await page.getByLabel("6 digit code").count()) === 0)
    await fix(page, "4-phone-sign-in-off")
    await page.getByLabel("Mobile number").fill("90000 00001")
    await page.getByRole("button", { name: "Get a code" }).click()
    const told = page.getByRole("status").filter({ hasText: "judges' test number" })
    check(`${vp}: judges' number: code screen with the fixed code`, await told.first().waitFor({ timeout: 10000 }).then(() => true, () => false)
          && /No text is sent/.test(await told.first().innerText()) && /246810/.test(await told.first().innerText())
          && (await page.getByLabel("6 digit code").count()) === 1)
    const resend = page.getByRole("button", { name: /^Resend code/ })
    check(`${vp}: judges' number: resend waits 30 s`, await resend.isDisabled())
    await fix(page, "5-judges-code")
    await page.getByRole("button", { name: "Change it" }).click()
    check(`${vp}: judges' number: "Wrong number? Change it" goes back`,
          await page.getByLabel("Mobile number").waitFor({ timeout: 5000 }).then(() => true, () => false))
    await page.getByLabel("Mobile number").fill("90000 00001")
    await page.getByRole("button", { name: "Get a code" }).click()
    await resend.waitFor()  // the code screen is back (its countdown starts when it appears)
    await page.clock.runFor(31_000)
    check(`${vp}: judges' number: resend opens after 30 s`, await resend.isEnabled())
    await page.getByLabel("6 digit code").fill("246810")
    await page.getByRole("button", { name: "Sign in with code" }).click()
    await page.waitForURL((u) => u.pathname !== "/login", { timeout: 15000 }).catch(() => {})
    check(`${vp}: judges' number opens the sample account`, new URL(page.url()).pathname !== "/login", page.url().replace(BASE, ""))
    await ctx.close()
  }

  // d) email sign-in code: where it went, change it, resend, dev outbox
  {
    const ctx = await context(vp)
    const page = await ctx.newPage()
    await page.goto(BASE + "/login")
    await page.getByRole("button", { name: "Sign in with an email code" }).click()
    const someone = freshEmail("otp")
    await page.getByLabel("Email").fill(someone)
    await page.getByRole("button", { name: "Email me a code" }).click()
    check(`${vp}: email sign-in code: where it went, change it, resend, outbox`,
          await page.getByRole("status").filter({ hasText: "dev outbox" }).first().waitFor({ timeout: 10000 }).then(() => true, () => false)
          && (await page.getByRole("button", { name: "Change it" }).count()) === 1
          && await page.getByRole("button", { name: /^Resend code in/ }).isDisabled()
          && (await page.getByRole("link", { name: /Open dev outbox/ }).count()) === 1)
    await fix(page, "6-email-sign-in-code")
    await ctx.close()
  }
}

await browser.close()
console.log(`${files.length} files in ${OUT}`)
const failed = results.filter((r) => !r).length
console.log(failed ? `${failed} FAILED of ${results.length}` : `all ${results.length} checks passed`)
process.exit(failed ? 1 : 0)

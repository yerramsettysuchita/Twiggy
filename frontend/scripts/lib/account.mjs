// Accounts for the check scripts. There is no guest mode: every script signs up for real (the code is read from the
// dev mailbox, GET /api/dev/mailbox, switched off in production, never a real inbox) or uses the sample account.
//   apiAccount(API, profile)          sign up with the answers, verify the email, save a delivery address; a token
//   uiSignup(page, BASE, API, ...)    the same journey through the real screens: the 3 questions on "/", sign up,
//                                     the email code, the location step
//   sampleToken(API)                  a session for the seeded sample account (sample@twiggy.example)
//   assertCleanCopy(page, where)      fails when a screen says "guest", "demo" or the old demo footer line
// Start the backend with EMAIL_SENDS_PER_IP_PER_HOUR=0 for long runs: every signup sends one email from 127.0.0.1.

let n = 0
export const freshEmail = (tag = "check") => `${tag}.${Date.now().toString(36)}.${(n++).toString(36)}@example.com`
export const PASSWORD = "check password 1"
/** A fresh, valid Indian mobile for a check account (9 then 9 digits from the clock and a counter; never the
 *  judges' test number, which starts 90000). Numbers are unique per account on the server. */
let p = 0
export const freshPhone = () => "9" + String(Date.now() % 1e8).padStart(8, "1") + String((p++) % 10)
export const SAMPLE = { email: "sample@twiggy.example", password: "twiggy-taste-2026" }
const PINCODE = { Bengaluru: "560001", Mumbai: "400001", Delhi: "110001", Hyderabad: "500001", Chennai: "600001", Pune: "411001" }

async function call(API, path, { token, method = "GET", body } = {}) {
  const r = await fetch(API + path, {
    method,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const data = r.status === 204 ? null : await r.json().catch(() => null)
  if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${JSON.stringify(data)}`)
  return data
}

/** The newest 6 digit code in the dev mailbox for this address. */
export async function mailboxCode(API, email, { tries = 20 } = {}) {
  for (let i = 0; i < tries; i++) {
    const mails = await call(API, `/api/dev/mailbox?email=${encodeURIComponent(email)}`)
    const m = mails.map((x) => /\b(\d{6})\b/.exec(x.body)).find(Boolean)
    if (m) return m[1]
    await new Promise((r) => setTimeout(r, 250))
  }
  throw new Error(`no code in the dev mailbox for ${email}`)
}

/**
 * A ready account over the API. `onboarded: false` signs up without answers and stops after the email code (the
 * account then opens on /onboarding); `address: false` stops before the delivery address (it opens on /location).
 * The address is saved at a public landmark's point (`landmark_id`, default the city's first), so the stored road
 * routes still apply to tracking.
 */
export async function apiAccount(API, { diet = "veg", allergens = [], city = "Bengaluru", name = "Check User", email = freshEmail(),
                                       landmark_id, budget, onboarded = true, address = true, phone = freshPhone() } = {}) {
  const answers = onboarded ? { diet, allergens, city, ...(budget ? { default_budget: budget } : {}) } : {}
  const { token } = await call(API, "/api/auth/signup", { method: "POST", body: { email, password: PASSWORD, name, ...(phone ? { phone } : {}), ...answers } })
  await call(API, "/api/auth/email/verify", { token, method: "POST", body: { code: await mailboxCode(API, email) } })
  if (!onboarded || !address) return token
  const presets = await call(API, "/api/addresses/presets")
  const lm = landmark_id ? presets.find((p) => p.id === landmark_id) : presets.find((p) => p.city === city)
  if (!lm) throw new Error(`no landmark ${landmark_id ?? city}`)
  await call(API, "/api/me/addresses", { token, method: "POST", body: {
    label: "home", flat: "12", building: "Check House", street: lm.area, landmark: lm.name, pincode: PINCODE[lm.city],
    city: lm.city, lat: lm.lat, lng: lm.lng, source: "search", make_default: true } })
  return token
}

export async function sampleToken(API) {
  return (await call(API, "/api/auth/login", { method: "POST", body: SAMPLE })).token
}

const DIET_LABEL = { veg: "Vegetarian", eggetarian: "Eggetarian", jain: "Jain", nonveg: "Non-veg" }
const ALLERGEN_LABEL = { dairy: "Dairy", gluten: "Gluten", soy: "Soy", peanut: "Peanut", tree_nut: "Tree nuts", egg: "Egg", shellfish: "Shellfish", fish: "Fish" }

/**
 * A new user through the screens: the 3 questions on "/", sign up, the code from the dev mailbox on /verify, then
 * the delivery address on /location (`how`: gps | search | map; for gps the browser context must grant geolocation
 * with a position). Ends when the store shows. Returns the email used.
 * `onStep(name)` is called on each screen (screenshots): onboarding-1..3, signup, verify, location-ask, location-pin.
 */
export async function uiSignup(page, BASE, API, { diet = "veg", allergens = [], city = "Bengaluru", name = "Check User", email = freshEmail("ui"),
                                                 start = true, how = "search", onStep, phone = freshPhone() } = {}) {
  if (start) await page.goto(BASE + "/", { waitUntil: "load" })
  await onboard(page, { diet, allergens, city, onStep })
  await page.waitForURL(/\/signup/)
  await page.getByLabel("Name").waitFor()
  await page.getByLabel("Name").fill(name)
  await page.getByLabel("Email").fill(email)
  await page.getByLabel("Mobile number").fill(phone)
  await page.getByLabel("Password").fill(PASSWORD)
  await onStep?.("signup")
  await page.getByRole("button", { name: "Create account" }).click()
  await page.waitForURL(/\/verify/)
  await page.getByLabel("6 digit code").waitFor()
  await page.getByText(email).waitFor()
  await page.getByLabel("6 digit code").fill(await mailboxCode(API, email))
  await onStep?.("verify")
  await page.getByRole("button", { name: "Verify email" }).click()
  await page.waitForURL(/\/location/)
  await addressStep(page, { how, city, onStep })
  return email
}

/** The three onboarding questions (on "/" signed out, or /onboarding signed in: then `signedIn`). */
export async function onboard(page, { diet = "veg", allergens = [], city = "Bengaluru", signedIn = false, onStep } = {}) {
  await page.getByRole("button", { name: DIET_LABEL[diet], exact: true }).click()
  await onStep?.("onboarding-1")
  await page.getByRole("button", { name: "Next", exact: true }).first().click()
  for (const a of allergens) await page.getByRole("button", { name: ALLERGEN_LABEL[a], exact: true }).click()
  await page.waitForTimeout(500)
  await onStep?.("onboarding-2")
  await page.getByRole("button", { name: allergens.length ? "Next" : "None, next", exact: true }).last().click()
  await page.getByRole("button", { name: city, exact: true }).click()
  await page.waitForTimeout(500)
  await onStep?.("onboarding-3")
  await page.getByRole("button", { name: signedIn ? "Show me safe food" : "Continue" }).click()
}

/**
 * The location step: the explanation, then GPS, a search or the map; the pin and the address form; save.
 * Ends when /location is left (Home or the page asked for).
 */
export async function addressStep(page, { how = "search", city = "Bengaluru", flat = "4B", query = city, onStep } = {}) {
  await page.getByRole("button", { name: "Use my current location" }).waitFor()
  await onStep?.("location-ask")
  if (how === "gps") await page.getByRole("button", { name: "Use my current location" }).click()
  else if (how === "map") await page.getByRole("button", { name: "Pick on the map" }).click()
  else {
    await page.getByLabel("Search for your address").fill(query)
    await page.getByRole("button", { name: "Search", exact: true }).click()
    await page.locator("ul button").first().click()
  }
  await page.getByRole("heading", { name: "Confirm your address" }).waitFor()
  await page.getByText(/Delivering in/).waitFor()
  await page.getByLabel("Flat / house no.").fill(flat)
  const street = page.getByLabel("Street and area")
  if (!(await street.inputValue())) await street.fill(`Main Road, ${city}`)
  const pin = page.getByLabel("Pincode")
  if (!(await pin.inputValue())) await pin.fill(PINCODE[city] ?? "560001")
  await page.waitForTimeout(400)
  await onStep?.("location-pin")
  await page.getByRole("button", { name: "Save address" }).click()
  await page.waitForURL((u) => u.pathname !== "/location")
}

/** Put a session token in the browser before any page script runs (a signed-in visitor). */
export async function signInWith(ctx, token) {
  await ctx.addInitScript((t) => localStorage.setItem("twiggy.token", t), token)
}

/** Words a product screen must never show: guest mode and demo wording are gone from Twiggy (25 Dec 2026). */
const BANNED = [/\bguests?\b/i, /\bdemo\b/i, /Twiggy is a demo/i, /no real money/i]

export async function assertCleanCopy(page, where) {
  const text = await page.evaluate(() => document.body?.innerText ?? "")
  const hit = BANNED.map((re) => re.exec(text)).find(Boolean)
  if (hit) {
    const at = text.indexOf(hit[0])
    throw new Error(`${where}: the screen says "${text.slice(Math.max(0, at - 40), at + 40).replace(/\s+/g, " ")}"`)
  }
}

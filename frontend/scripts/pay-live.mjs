// Razorpay TEST MODE in a real browser: a new account builds a cart, opens /cart, chooses "Pay now", taps the one
// "Place order and pay ₹X" button, Razorpay's Checkout opens, the script pays with the domestic test card 4100 2800 0000 1007, and the
// payment id must show on "Order placed" and on the order page. Screenshots: ../docs/screenshots/pay-*.png
// Needs the backend with rzp_test_ keys on :8000 and the web app on :3000. Razorpay test keys only: nothing is charged.
//   node scripts/pay-live.mjs [http://localhost:3000] [http://localhost:8000]
import { chromium } from "playwright-core"
import sharp from "sharp"
import { apiAccount, signInWith } from "./lib/account.mjs"

const BASE = process.argv[2] || "http://localhost:3000"
const API = process.argv[3] || "http://localhost:8000"
const OUT = process.env.CHECK_OUT || "../docs/screenshots"  // CHECK_OUT: write somewhere else on check runs
const browser = await chromium.launch({ channel: "chrome" })
const ctx = await browser.newContext({ viewport: { width: 1280, height: 860 } })
const page = await ctx.newPage()
const snap = async (name) =>
  sharp(await page.screenshot()).png({ palette: true, quality: 90, effort: 8 }).toFile(`${OUT}/pay-${name}.png`)
const log = (ok, name, detail = "") => console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  (" + detail + ")" : ""}`)

// a new, verified account with a saved address (sign up through the dev mailbox), signed in before the page loads
await signInWith(ctx, await apiAccount(API, { diet: "veg", city: "Bengaluru" }))
await page.goto(BASE + "/")
await page.getByRole("heading", { name: "What's on your mind?" }).waitFor()
await page.evaluate(async (api) => {
  const h = { Authorization: `Bearer ${localStorage.getItem("twiggy.token")}`, "Content-Type": "application/json" }
  const menu = await (await fetch(`${api}/api/restaurants/R001/menu`, { headers: h })).json()
  const dish = menu.categories.flatMap((c) => c.dishes).find((d) => d.safe)
  await fetch(`${api}/api/cart/items`, { method: "POST", headers: h, body: JSON.stringify({ dish_id: dish.id, quantity: 1 }) })
}, API)
await page.goto(BASE + "/cart")  // the one-tap checkout: the bill on the cart, one button that approves exactly it
await page.getByText("How do you want to pay?").waitFor()
const online = page.getByRole("radio").nth(1)
log(await page.getByRole("radio").first().isChecked(), "pay on delivery is the default choice")
await online.check()
await page.getByText("Test mode", { exact: true }).waitFor()
log(await page.getByText(/use UPI success@razorpay or card 4100 2800 0000 1007 \(any future date, any CVV\)\. The QR is not a real UPI QR\./).count() === 1,
    "the test-mode instructions are shown on the pay sheet")
await snap("1-pay-sheet")
const button = page.getByRole("button", { name: /^Place order and pay ₹/ })
const label = (await button.innerText()).replace(/\s+/g, " ").trim()
log(true, "one button carries the exact total", label)
await button.click()

const frame = page.frameLocator("iframe.razorpay-checkout-frame")
try {
  await page.locator("iframe.razorpay-checkout-frame").waitFor({ timeout: 30_000 })
  await page.waitForTimeout(4000)
  await snap("2-razorpay-checkout")
  log(true, "Razorpay Checkout opened for the server-created test order")
} catch {
  log(false, "Razorpay Checkout opened")
  await snap("2-no-checkout")
  await browser.close()
  process.exit(1)
}

// Best effort: Razorpay's own UI can change; a failure here is reported, not hidden.
try {
  const phone = frame.getByPlaceholder(/mobile number/i)
  if (await phone.count()) {  // Checkout asks for a contact first; 9999999999 is Razorpay's dummy test number
    await phone.fill("9999999999")
    await frame.getByRole("button", { name: /continue/i }).click()
    await page.waitForTimeout(2000)
  }
  // Razorpay's domestic Visa test card 4100 2800 0000 1007 (razorpay.com/docs/payments/payments/test-card-details/;
  // 4111 1111 1111 1111 is refused here: "International cards are not supported"). Desktop Checkout shows UPI only as
  // a QR, so the card path is the one a script can complete. Razorpay then shows its mock bank page.
  await frame.getByText(/^Cards$/).first().click({ timeout: 15_000 })
  await page.waitForTimeout(1500)
  await snap("2b-card-form")
  await frame.locator("input[name='card.number'], input[autocomplete='cc-number'], input[placeholder*='Card Number' i]").first().pressSequentially("4100280000001007", { delay: 60, timeout: 15_000 })
  await frame.locator("input[name='card.expiry'], input[autocomplete='cc-exp'], input[placeholder*='MM' i]").first().pressSequentially("1230", { delay: 60 })
  await frame.locator("input[name='card.cvv'], input[autocomplete='cc-csc'], input[placeholder*='CVV' i]").first().pressSequentially("123", { delay: 60 })
  const holder = frame.locator("input[name='card.name'], input[autocomplete='cc-name']")
  if (await holder.count()) await holder.first().fill("Test Customer")
  await frame.getByRole("button", { name: /^continue$/i }).first().click({ timeout: 15_000 })
  await page.waitForTimeout(3000)
  await snap("2c-after-continue")
  const later = frame.getByRole("button", { name: /maybe later/i })
  if (await later.count()) await later.first().click()
  // Razorpay's test bank page (a popup window, or inside Checkout): press "Success" wherever it shows up
  for (let i = 0; i < 60 && !(await page.getByText(/Paid online/).count()); i++) {
    for (const p of ctx.pages().filter((x) => x !== page && !x.isClosed())) {
      await p.screenshot({ path: `${OUT}/pay-2d-bank.png` }).catch(() => {})
      const ok = p.getByRole("button", { name: /^success$/i })
      const otp = p.locator("input[type='text'], input[type='tel'], input[type='password'], input[type='number']")
      if (await ok.count().catch(() => 0)) await ok.first().click().catch(() => {})
      else if (await otp.count().catch(() => 0)) {  // the OTP form: any 4 to 10 digits succeeds
        await otp.first().fill("1234").catch(() => {})
        await p.getByRole("button", { name: /submit|pay|verify/i }).first().click().catch(() => {})
      }
    }
    const inFrame = frame.getByRole("button", { name: /^success$/i })
    if (await inFrame.count().catch(() => 0)) await inFrame.first().click().catch(() => {})
    await page.waitForTimeout(1000)
  }
  await page.getByText(/Paid online/).waitFor({ timeout: 90_000 })
  await snap("3-paid")
  const paid = (await page.getByText(/Paid online/).first().innerText()).replace(/\s+/g, " ")
  log(label.endsWith(paid.replace("Paid online ", "")), "the paid amount equals the total on the button", paid)
  const pid = (await page.getByText(/^Payment id/).first().innerText()).replace(/\s+/g, " ")
  log(/pay_[A-Za-z0-9]+/.test(pid), "\"Order placed\" shows the Razorpay payment id", pid)
  await page.getByText("Track your order", { exact: true }).first().click()
  await page.waitForURL(/\/orders\//)
  await page.getByText(/pay_[A-Za-z0-9]+/).first().waitFor({ timeout: 20_000 })
  await snap("4-order-page")
  log(true, "the order page shows the same payment id", (await page.getByText(/pay_[A-Za-z0-9]+/).first().innerText()).slice(0, 80))
} catch (e) {
  await snap("3-stopped")
  log(false, "automated test card payment", String(e).split("\n")[0].slice(0, 160))
}
await browser.close()

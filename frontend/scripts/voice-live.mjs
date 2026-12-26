/**
 * D4 Hinglish voice, in a real browser, at 390 and 1440 px:
 *   - the mic appears in Genie's composer (only where the browser has SpeechRecognition);
 *   - a spoken "haan" with no bill waiting is NOT sent: Genie says so, and no order exists;
 *   - a spoken request fills the cart, and the cart is read back (restaurant, lines, total, "say yes or haan");
 *   - a spoken "haan" after the read back places exactly that bill;
 *   - a Hinglish request gets the Hinglish read back ("Aapka cart ... haan bolein").
 * The microphone and the voice are scripted in the page (a stand-in SpeechRecognition that "hears" the next phrase,
 * and a speechSynthesis.speak that records what would be said): no audio, no network speech service.
 * Run against scripts/review_server_mock_genie.py (Genie's mock brain: no LLM call, no cost).
 *
 *   node scripts/voice-live.mjs [base] [api]
 * Output: docs/screenshots/voice/
 */
import { chromium } from "playwright-core"
import { mkdirSync } from "node:fs"
import { fileURLToPath } from "node:url"
import { apiAccount, assertCleanCopy, signInWith } from "./lib/account.mjs"

const BASE = process.argv[2] ?? "http://localhost:3100"
const API = process.argv[3] ?? "http://localhost:8100"
const OUT = fileURLToPath(new URL("../../docs/screenshots/voice/", import.meta.url))
mkdirSync(OUT, { recursive: true })

const results = []
function check(name, ok, detail = "") {
  results.push(!!ok)
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  (${detail})` : ""}`)
}

/** The scripted microphone and voice, installed before any page script runs. */
function fakeSpeech() {
  window.__heard = []
  window.__said = []
  window.__next = ""
  class FakeRecognition {
    start() {
      const phrase = window.__next
      window.__heard.push(phrase)
      // interim words first (so "Heard: ..." shows), then the final phrase, then the end of listening
      setTimeout(() => this.onresult?.({ resultIndex: 0, results: [Object.assign([{ transcript: phrase.split(" ")[0] }], { isFinal: false })] }), 150)
      setTimeout(() => {
        this.onresult?.({ resultIndex: 0, results: [Object.assign([{ transcript: phrase }], { isFinal: true })] })
        this.onend?.()
      }, window.__hold ?? 700)
    }
    stop() { this.onend?.() }
    abort() {}
  }
  window.SpeechRecognition = FakeRecognition
  window.webkitSpeechRecognition = FakeRecognition
  if (window.speechSynthesis) {
    window.speechSynthesis.speak = (u) => window.__said.push(u.text)
    window.speechSynthesis.cancel = () => {}
  }
}

const browser = await chromium.launch({ channel: "chrome" })
for (const [vp, width, height] of [["390", 390, 844], ["1440", 1440, 900]]) {
  const W = `@${vp}`
  const token = await apiAccount(API, { diet: "veg", city: "Bengaluru" })
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: width < 600 ? 2 : 1, reducedMotion: "reduce" })
  await signInWith(ctx, token)
  await ctx.addInitScript(fakeSpeech)
  const page = await ctx.newPage()
  await page.goto(BASE + "/")
  await page.getByRole("heading", { name: "What's on your mind?" }).waitFor()
  await page.getByRole("button", { name: "Genie", exact: true }).first().click()
  const genie = page.getByRole("region", { name: "Genie, your food assistant" })
  await genie.getByText("What are you hungry for?").waitFor()
  const mic = genie.getByRole("button", { name: "Speak to Genie" })
  check(`${W} mic in Genie's composer`, await mic.isVisible())
  const say = async (phrase, hold) => { await page.evaluate(([p, h]) => { window.__next = p; window.__hold = h }, [phrase, hold]); await mic.click() }
  const said = () => page.evaluate(() => window.__said.at(-1) ?? "")
  const orders = async () => (await (await fetch(`${API}/api/orders`, { headers: { Authorization: `Bearer ${token}` } })).json())

  // 1. "haan" with nothing to say yes to: not sent, told why
  await say("haan")
  const note = genie.getByRole("status").filter({ hasText: "There is no bill waiting for a yes yet" })
  check(`${W} a spoken "haan" before any bill is not sent, and Genie says why`,
        await note.waitFor({ timeout: 5000 }).then(() => true, () => false)
        && (await genie.locator("p.bg-accent-600").count()) === 0 && /no bill waiting/.test(await said()))
  const none = await orders()
  check(`${W} no order exists`, (none.items ?? none).length === 0)
  await page.screenshot({ path: `${OUT}1-haan-before-bill-${vp}.png` })

  // 2. a spoken request: listening state, then the cart is read back
  await say("order 1 mysore masala dosa", 2500)
  await genie.getByText(/Heard: /).waitFor({ timeout: 3000 }).catch(() => {})
  check(`${W} listening shows what was heard so far`, await genie.getByText(/Heard: /).isVisible().catch(() => false))
  check(`${W} the mic shows it is listening`, (await genie.getByRole("button", { name: "Stop listening" }).getAttribute("aria-pressed")) === "true")
  await page.screenshot({ path: `${OUT}2-listening-${vp}.png` })
  const confirm = genie.getByRole("button", { name: /Confirm and place/ })
  await confirm.waitFor({ timeout: 20000 })
  await page.waitForFunction(() => /Your cart from/.test(window.__said.at(-1) ?? ""), null, { timeout: 5000 }).catch(() => {})
  const back = await said()
  check(`${W} the cart is read back: restaurant, the line, total, "say yes or haan"`,
        /^Your cart from .+: 1 .*Masala Dosa.*\. Total \d+ rupees, with food, delivery and GST\. .*Say yes or haan to place it/i.test(back), back)
  await page.screenshot({ path: `${OUT}3-cart-read-back-${vp}.png` })

  // 3. "haan" after the read back places exactly that bill
  const total = Number((await confirm.innerText()).replace(/[^\d]/g, ""))
  await say("haan")
  await genie.getByText(/Order #\S+ placed/).waitFor({ timeout: 20000 })
  const placed = await orders()
  const list = placed.items ?? placed
  check(`${W} a spoken "haan" after the read back places exactly that bill`, list.length === 1 && Math.round(list[0].bill?.total ?? list[0].total) === total,
        `${list.length} order(s), ₹${total}`)
  await page.screenshot({ path: `${OUT}4-placed-by-voice-${vp}.png` })

  // 4. Hinglish: the read back follows the chat's language
  await page.evaluate(() => sessionStorage.removeItem("twiggy.genie.conv"))
  await page.reload()
  await page.getByRole("button", { name: "Genie", exact: true }).first().click()
  await genie.getByText("What are you hungry for?").waitFor()
  await say("mujhe 1 mysore masala dosa chahiye")
  await genie.getByRole("button", { name: /Confirm and place/ }).waitFor({ timeout: 20000 })
  await page.waitForFunction(() => /Aapka cart/.test(window.__said.at(-1) ?? ""), null, { timeout: 5000 }).catch(() => {})
  const hi = await said()
  check(`${W} Hinglish request: Hinglish read back ("Aapka cart ... haan bolein")`, /^Aapka cart, .+ se: .*Total \d+ rupaye.*haan bolein/.test(hi), hi)
  await assertCleanCopy(page, `voice ${vp}`).then(() => check(`${W} clean copy`, true), (e) => check(`${W} clean copy`, false, e.message))
  const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  check(`${W} no sideways scroll`, extra <= 0, `${extra}px`)
  await ctx.close()
}
await browser.close()
const passed = results.filter(Boolean).length
console.log(`voice live: ${passed}/${results.length} checks passed; screenshots in docs/screenshots/voice/`)
process.exit(passed === results.length ? 0 : 1)

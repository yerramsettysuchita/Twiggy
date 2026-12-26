/**
 * Phase 4.5 Batch C, the group order room, on three phones at once (three browser contexts, 390 x 844):
 *   host Meera (signed in) opens a room from R001, sets a budget and a UPI id, shares the link (QR on screen);
 *   Priya joins with the link (no account) and picks Lemon Rice; Arjun joins with a peanut allergy, so the server
 *   flags Priya's pick for him; checkout stays locked until the host confirms the removal; Arjun picks, the host
 *   asks for a combo for everyone who has not picked; the split and the UPI link show for members only; the host
 *   checks out through the usual bill preview and confirmation id; every phone sees the order placed.
 *   Arjun's phone has the live stream blocked on purpose, to prove the polling fallback keeps it in step.
 *
 *   node scripts/group-live.mjs [base] [api]          (defaults: the review servers on 3100 and 8100)
 *
 * Output: docs/screenshots/phase45/group/ (screenshots at 390 and a 1440 host view, one video per phone, and
 * three-phones.mp4 side by side when ffmpeg is on the PATH). Every step is checked on screen.
 */
import { chromium } from "playwright-core"
import { execFileSync } from "node:child_process"
import { mkdirSync, readdirSync, renameSync, rmSync } from "node:fs"
import { fileURLToPath } from "node:url"
import { apiAccount, assertCleanCopy, signInWith } from "./lib/account.mjs"

const BASE = process.argv[2] ?? "http://localhost:3100"
const API = process.argv[3] ?? "http://localhost:8100"
const OUT = fileURLToPath(new URL("../../docs/screenshots/phase45/group/", import.meta.url))
const VID = `${OUT}video-raw/`
rmSync(VID, { recursive: true, force: true })
mkdirSync(VID, { recursive: true })

const results = []
const check = (name, ok, extra = "") => { results.push(ok); console.log(`${ok ? "PASS" : "FAIL"}  ${name}${extra ? `  (${extra})` : ""}`) }
const visible = (loc, timeout = 10000) => loc.first().waitFor({ timeout }).then(() => true, () => false)
const browser = await chromium.launch({ channel: "chrome" })

const hostToken = await apiAccount(API, { diet: "veg", allergens: [], city: "Bengaluru", name: "Meera", budget: 2000 })
const phone = { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, reducedMotion: "reduce", isMobile: true, hasTouch: true,
                recordVideo: { dir: VID, size: { width: 390, height: 844 } }, permissions: ["clipboard-read", "clipboard-write"] }
// all three phones start together so the videos line up
const [hostCtx, priyaCtx, arjunCtx] = await Promise.all([browser.newContext(phone), browser.newContext(phone), browser.newContext(phone)])
await signInWith(hostCtx, hostToken)
await arjunCtx.route("**/api/groups/*/events", (r) => r.abort())  // Arjun's network drops the stream: polling must take over
const [host, priya, arjun] = await Promise.all([hostCtx.newPage(), priyaCtx.newPage(), arjunCtx.newPage()])
const names = new Map([[host, "host"], [priya, "priya"], [arjun, "arjun"]])
const snap = (page, step, full = false) => page.screenshot({ path: `${OUT}${step}-${names.get(page)}-390.png`, fullPage: full })
const noSideScroll = async (page, where) => {
  const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  check(`${where}: no sideways scroll`, extra <= 0, `${extra}px`)
}
const picks = (page) => page.getByRole("region", { name: "Picked so far" })
const people = (page) => page.getByRole("region", { name: "Who is in" })

// ---- host opens the room
await host.goto(`${BASE}/restaurants/R001`)
await host.getByRole("button", { name: "Start a group order" }).click()
await host.waitForURL(/\/group\/[A-Za-z0-9_-]{8,24}$/, { timeout: 15000 })
const code = host.url().split("/group/")[1]
check("host: room opened from the restaurant page", code.length >= 12, `code length ${code.length}`)
const link = (await host.getByTestId("room-link").innerText()).trim()
check("host: share link shown", link === `${BASE}/group/${code}`)
check("host: QR code drawn", await visible(host.locator('[aria-label="QR code for the room link"] svg')))
await host.getByLabel("Group budget (₹, final total)").fill("1500")
await host.getByLabel("Your UPI id, for split requests").fill("meera.check@okaxis")
await host.getByRole("button", { name: "Save", exact: true }).click()
check("host: budget and UPI saved", await visible(host.getByText("Group budget ₹1,500")))
check("host: stream is live", await visible(host.getByRole("status").filter({ hasText: "Live" }), 15000))
await snap(host, "1-room-open")

// ---- Priya joins by link, no account
await priya.goto(link)
check("priya: invitation names host and restaurant", await visible(priya.getByText(/Meera invited you to order together from/)))
await priya.getByLabel("Your name").fill("Priya")
await snap(priya, "2-join-form")
await priya.getByRole("button", { name: "Join the group order" }).click()
check("priya: inside the room", await visible(people(priya).getByText("Priya · you")))
check("host: sees Priya join live", await visible(people(host).getByText("Priya", { exact: true }), 8000))
await priya.getByRole("button", { name: "Add Lemon Rice (Regular)" }).first().click()
check("host: sees Priya's pick live", await visible(picks(host).getByText("1 × Lemon Rice (Regular)"), 8000))

// ---- Arjun joins with a peanut allergy: the server flags Priya's pick for him
await arjun.goto(link)
await arjun.getByLabel("Your name").fill("Arjun")
await arjun.locator("label").filter({ hasText: /^Peanut$/ }).click()
await arjun.getByRole("button", { name: "Join the group order" }).click()
check("arjun: inside the room", await visible(people(arjun).getByText("Arjun · you")))
check("arjun: his safe menu has no Lemon Rice", await visible(arjun.getByRole("button", { name: /^Add Medu Vada/ }))
      && (await arjun.getByRole("button", { name: /^Add Lemon Rice/ }).count()) === 0)
check("host: flag shown with Arjun's reason", await visible(picks(host).getByText(/Flagged for Arjun/), 8000))
check("priya: told the host will confirm", await visible(picks(priya).getByText(/The host will confirm the removal/), 8000))
const checkoutBtn = host.getByRole("button", { name: /^Check out · / })
check("host: checkout locked while a flag waits", await checkoutBtn.isDisabled())
await snap(host, "3-flag-waiting", true)
await snap(priya, "3-flag-waiting")
check("arjun: polling fallback after the stream fails", await visible(arjun.getByRole("status").filter({ hasText: "Updating every few seconds" }), 25000))
await host.getByRole("button", { name: "Remove Lemon Rice (Regular), confirm" }).click()
check("host: removal confirmed", await visible(host.getByText(/Removed Lemon Rice \(Regular\)\. Thanks for confirming\./)))
check("priya: flag gone on her phone", await visible(picks(priya).getByText("Nothing yet."), 8000))

// ---- picks, combo, split, UPI
await arjun.getByRole("button", { name: /^Add Medu Vada/ }).first().click()
check("priya: sees Arjun's pick live", await visible(picks(priya).getByText(/× Medu Vada.*/), 8000))
await host.getByRole("button", { name: "Suggest a combo" }).click()
check("host: combo added for the rest", await visible(host.getByText("Added a safe pick for everyone who had not chosen.")))
const rows = await picks(host).locator("li").count()
check("host: three picks, one per person", rows === 3, `${rows} picks`)
check("arjun: polling picked up the combo", await visible(picks(arjun).getByText(/· Priya/), 12000))
const totals = (page) => page.getByRole("region", { name: "Total" })
const priyaPay = priya.getByRole("link", { name: /^Pay the host ₹[\d,]+ by UPI$/ })
check("priya: UPI link to the host", await visible(priyaPay, 8000))
const href = await priyaPay.getAttribute("href")
check("priya: link carries host id, amount, INR", /^upi:\/\/pay\?pa=meera\.check%40okaxis|^upi:\/\/pay\?pa=meera\.check@okaxis/.test(href ?? "") && /&am=\d+(\.\d+)?/.test(href) && /cu=INR/.test(href), href?.slice(0, 60))
check("priya: never sees the host's UPI id in the text", !(await priya.locator("#main").innerText()).includes("meera.check@okaxis"))
check("host: no pay link for the host", (await host.getByRole("link", { name: /Pay the host/ }).count()) === 0)
const splitText = await totals(host).innerText()
check("host: split lists all three", ["Meera (host)", "Priya", "Arjun"].every((n) => splitText.includes(n)))
const amounts = [...splitText.matchAll(/₹([\d,]+)/g)].map((m) => Number(m[1].replace(/,/g, "")))
check("host: split adds up to the total", amounts.length >= 4 && amounts.slice(-3).reduce((a, b) => a + b, 0) === amounts[0], amounts.join(" "))
for (const p of [host, priya, arjun]) {
  await noSideScroll(p, `${names.get(p)} room`)
  await assertCleanCopy(p, `${names.get(p)} room`)
  check(`${names.get(p)}: one main landmark`, (await p.locator("main").count()) === 1)
}
await snap(host, "4-split", true)
await snap(priya, "4-split", true)
await snap(arjun, "4-split")

// a desktop look at the same room, as the host
const desk = await browser.newContext({ viewport: { width: 1440, height: 900 }, reducedMotion: "reduce" })
await signInWith(desk, hostToken)
const deskPage = await desk.newPage()
await deskPage.goto(link)
await visible(picks(deskPage).getByText(/· Priya/))
await deskPage.screenshot({ path: `${OUT}4-split-host-1440.png` })
const deskExtra = await deskPage.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
check("host 1440: no sideways scroll", deskExtra <= 0, `${deskExtra}px`)
await desk.close()

// ---- checkout through the usual gate
await checkoutBtn.click()
const sheet = host.getByRole("dialog")
await sheet.getByRole("button", { name: /^Place order/ }).waitFor()  // one-tap checkout: the bill is on the cart
const ackBox = sheet.locator('input[type="checkbox"]:not([role="switch"])')
if (await ackBox.count()) await ackBox.first().check()
check("arjun: changes paused at checkout", await visible(arjun.getByText("The host is checking out. Changes are paused."), 12000))
await snap(host, "5-bill-preview")
await sheet.getByRole("button", { name: /^Place order/ }).click()
check("host: order placed", await visible(sheet.getByText("Track your order"), 15000))
await host.keyboard.press("Escape")
check("host: room shows the order", await visible(host.getByText(/The host placed this order \(/), 10000))
check("priya: sees the order placed", await visible(priya.getByText(/The host placed this order/), 10000))
check("arjun: sees the order placed (polling)", await visible(arjun.getByText(/The host placed this order/), 12000))
await snap(priya, "6-ordered")
await snap(host, "6-ordered")

// ---- videos: one per phone, then side by side
const vids = await Promise.all([host, priya, arjun].map((p) => p.video()))
await Promise.all([hostCtx.close(), priyaCtx.close(), arjunCtx.close()])
const files = []
for (const [i, v] of vids.entries()) {
  const to = `${OUT}phone-${["host", "priya", "arjun"][i]}.webm`
  rmSync(to, { force: true })
  renameSync(await v.path(), to)
  files.push(to)
}
rmSync(VID, { recursive: true, force: true })
try {
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", ...files.flatMap((f) => ["-i", f]),
    "-filter_complex", "[0:v][1:v][2:v]hstack=inputs=3[v]", "-map", "[v]", "-c:v", "libx264", "-pix_fmt", "yuv420p",
    `${OUT}three-phones.mp4`])
  check("three-phone video written", readdirSync(OUT).includes("three-phones.mp4"))
} catch (e) {
  console.log(`(no side-by-side video: ${String(e.message).split("\n")[0]})`)
}

await browser.close()
const passed = results.filter(Boolean).length
console.log(`\n${passed}/${results.length} checks passed`)
process.exit(passed === results.length ? 0 : 1)

// PWA install check in real Chrome on the production build: Chrome's own installability verdict (DevTools
// protocol Page.getInstallabilityErrors), the manifest fields PWABuilder needs, icons that load, the service
// worker in control, the offline page with the network cut, and assetlinks.json for the Android app.
//   node scripts/pwa-check.mjs [http://localhost:3000]
import { mkdtempSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { chromium } from "playwright-core"
import { assertCleanCopy } from "./lib/account.mjs"

const BASE = process.argv[2] || "http://localhost:3000"
let fails = 0
const log = (ok, name, detail = "") => {
  if (!ok) fails++
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  (" + detail + ")" : ""}`)
}
// a real (non incognito) profile: Chrome never offers install in incognito
const profile = mkdtempSync(join(tmpdir(), "twiggy-pwa-"))
const ctx = await chromium.launchPersistentContext(profile, { channel: "chrome", viewport: { width: 412, height: 860 } })
const page = ctx.pages()[0] ?? await ctx.newPage()
await page.goto(BASE + "/")
await page.waitForFunction(() => navigator.serviceWorker?.controller || navigator.serviceWorker?.ready, null, { timeout: 15000 })
await page.reload() // the second load is controlled by the worker
const controlled = await page.evaluate(async () => {
  await navigator.serviceWorker.ready
  return !!navigator.serviceWorker.controller
})
log(controlled, "service worker registered and controls the page")
// the installed app opens on the first page: the 3 questions, signed out
log(await page.getByRole("button", { name: "Vegetarian", exact: true }).count() === 1, "start_url opens the first page (the 3 questions)")
log(await assertCleanCopy(page, "first page").then(() => true, (e) => (console.log(e.message), false)), "no guest or demo wording")

const cdp = await ctx.newCDPSession(page)
const { installabilityErrors } = await cdp.send("Page.getInstallabilityErrors")
log(installabilityErrors.length === 0, "Chrome says the app is installable",
  installabilityErrors.map((e) => e.errorId).join(", ") || "no installability errors")

const m = await (await fetch(BASE + "/manifest.webmanifest")).json()
for (const k of ["id", "name", "short_name", "start_url", "display", "theme_color", "background_color"]) {
  log(!!m[k], `manifest has ${k}`, String(m[k] ?? ""))
}
const sizes = m.icons.map((i) => `${i.sizes}/${i.purpose}`)
log(sizes.includes("512x512/maskable") && sizes.includes("192x192/any"), "icons 192 any + 512 maskable", sizes.join(" "))
for (const i of m.icons) {
  const r = await fetch(BASE + i.src)
  // each icon must be served as the type the manifest declares (PNG unless it says otherwise, e.g. the SVG)
  const want = i.type ?? "image/png"
  log(r.ok && r.headers.get("content-type")?.startsWith(want), `icon loads ${i.src}`, want)
}
const al = await fetch(BASE + "/.well-known/assetlinks.json")
log(al.ok && Array.isArray(await al.json()), "assetlinks.json served (JSON list)", al.headers.get("content-type"))

await ctx.setOffline(true)
await page.goto(BASE + "/restaurants").catch((e) => console.log("offline goto:", e.message.split("\n")[0]))
await page.getByRole("heading", { name: "You are offline" }).waitFor({ timeout: 8000 }).catch(() => {})
const text = (await page.locator("body").innerText().catch(() => "")).slice(0, 160).replace(/\s+/g, " ")
log(/You are offline/.test(text) && page.url().includes("/offline.html?from=%2Frestaurants"),
  "offline page shown with no network, remembering the page", page.url().replace(BASE, ""))
log(await assertCleanCopy(page, "offline page").then(() => true, (e) => (console.log(e.message), false)), "offline page: no guest or demo wording")
await ctx.setOffline(false)

await ctx.close()
rmSync(profile, { recursive: true, force: true })
console.log(fails ? `${fails} FAILED` : "all passed")
process.exit(fails ? 1 : 0)

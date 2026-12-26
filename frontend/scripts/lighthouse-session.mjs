// Lighthouse (mobile) on the pages a real user sees: a new, verified and onboarded account (signed up through the
// dev mailbox) is put in localStorage first, then Lighthouse audits each page in that same browser (storage kept).
// --anon audits as a signed-out visitor instead (the first page with the 3 questions, log in, sign up, information pages).
// Lighthouse and Puppeteer are not project dependencies (too heavy for every install); run it with:
//   npm i --no-save lighthouse@12 puppeteer-core@24
//   node scripts/lighthouse-session.mjs [http://localhost:3000] [http://localhost:8000] [--runs 3] [--pages /,/credits] [--anon]
//   (--pages /orders/new places a pay-on-delivery order first and audits its tracking page)
// Each page is audited N times (default 3) and the MEDIAN performance score is reported, because one
// Lighthouse run on a laptop varies by several points.
import lighthouse from "lighthouse"
import puppeteer from "puppeteer-core"
import { apiAccount } from "./lib/account.mjs"

const argv = process.argv.slice(2)
const ri = argv.indexOf("--runs")
const RUNS = ri >= 0 ? Number(argv.splice(ri, 2)[1]) || 3 : 3
const pi = argv.indexOf("--pages")
const ONLY = pi >= 0 ? argv.splice(pi, 2)[1].split(",") : null
const ai = argv.indexOf("--anon")
const ANON = ai >= 0 && !!argv.splice(ai, 1)
const BASE = argv[0] || "http://localhost:3000"
const API = argv[1] || "http://localhost:8000"
const CHROME = process.env.CHROME_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe"
const PAGES = ONLY ?? (ANON ? ["/", "/login", "/signup", "/terms"] : ["/", "/restaurants", "/restaurants/R001", "/profile", "/design"])

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true })
const page = await browser.newPage()
await page.goto(BASE + "/")
const token = ANON ? null : await apiAccount(API, { diet: "veg", allergens: ["peanut"], city: "Bengaluru" })
if (token) await page.evaluate((t) => localStorage.setItem("twiggy.token", t), token)
console.log(ANON ? "signed out (public pages)" : "signed in as a new account: veg, peanut allergy, Bengaluru")
// "/orders/new" in --pages: place one pay-on-delivery order for this account (cart, preview, place: the same API the
// app uses) and audit its live tracking page
if (token && PAGES.includes("/orders/new")) {
  const h = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }
  const menu = await (await fetch(`${API}/api/restaurants/R001/menu`, { headers: h })).json()
  const dish = menu.categories.flatMap((c) => c.dishes).find((d) => d.safe)
  await fetch(`${API}/api/cart/items`, { method: "POST", headers: h, body: JSON.stringify({ dish_id: dish.id, quantity: 1 }) })
  const pv = await (await fetch(`${API}/api/orders/preview`, { method: "POST", headers: h, body: "{}" })).json()
  const o = await (await fetch(`${API}/api/orders`, { method: "POST", headers: h, body: JSON.stringify({ confirmation_id: pv.confirmation_id }) })).json()
  PAGES.splice(PAGES.indexOf("/orders/new"), 1, `/orders/${o.order_id}`)
}

const median = (xs) => [...xs].sort((a, b) => a - b)[Math.floor(xs.length / 2)]
let worst = 100
for (const path of PAGES) {
  const perf = [], lcp = [], tbt = [], cls = [], si = []
  let other = {}, el = "?", fails = []
  for (let i = 0; i < RUNS; i++) {
    const res = await lighthouse(BASE + path, { disableStorageReset: true, logLevel: "error",
      onlyCategories: ["performance", "accessibility", "best-practices", "seo"] }, undefined, page)
    const { categories: c, audits: a } = res.lhr
    perf.push(Math.round(c.performance.score * 100))
    lcp.push(a["largest-contentful-paint"].numericValue)
    tbt.push(a["total-blocking-time"].numericValue)
    cls.push(a["cumulative-layout-shift"].numericValue)
    si.push(a["speed-index"].numericValue)
    other = { a11y: Math.round(c.accessibility.score * 100), bp: Math.round(c["best-practices"].score * 100), seo: Math.round(c.seo.score * 100) }
    el = a["largest-contentful-paint-element"].details?.items?.[0]?.items?.[0]?.node?.nodeLabel ?? "?"
    fails = ["accessibility", "best-practices"].flatMap((cat) => c[cat].auditRefs
      .filter((x) => x.weight > 0 && a[x.id].score !== null && a[x.id].score < 1).map((x) => `${cat}: ${a[x.id].title}`))
  }
  const p = median(perf)
  worst = Math.min(worst, p, other.a11y, other.bp)
  console.log(`${path.padEnd(18)} performance ${p} (runs ${perf.join(",")}) | accessibility ${other.a11y} | best-practices ${other.bp} | seo ${other.seo} | LCP ${(median(lcp) / 1000).toFixed(1)} s | TBT ${Math.round(median(tbt))} ms | CLS ${median(cls).toFixed(3)} | SI ${(median(si) / 1000).toFixed(1)} s`)
  console.log(`   LCP element: ${el.slice(0, 80)}`)
  for (const f of fails) console.log(`   - ${f}`)
}
await browser.close()
console.log(worst >= 90 ? "all pages 90+ (performance median, accessibility, best practices)" : `BELOW 90: worst ${worst}`)

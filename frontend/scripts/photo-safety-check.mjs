// The personal photo rule, checked in the real app (owner, 25 Dec 2026): no page shows a photo of a dish that is
// unsafe for the signed-in user's diet or allergens, open or closed restaurant.
//
// For 6 cities x 4 diets (each with an allergen), as a fresh account: the home page (rails, collections, cuisine
// circles), the listing, and the restaurant pages most at risk (every closed restaurant and every restaurant whose
// signature dish is unsafe for this user, plus the first two others). Every food photo on screen (an <img> from
// /food/ or Unsplash) must sit in a [data-photo-kind] container, and:
//   dish    -> the dish is safe for this user (the menu API's own verdict) and the photo is one of THAT dish's photos
//   neutral -> the photo is the cuisine's neutral photo (no meat, fish or egg; check_photos.py rule 7), and on a
//              restaurant card or banner the restaurant really has nothing safe for this user. For the Jain
//              profile it must be the cuisine's photo from the Jain-reviewed set (no onion, garlic, potato or
//              other root vegetable either; check_photos.py rule 9), never the regular one
//   hidden / none -> no photo at all (an unsafe dish card, or a dish with no reviewed photo)
//   category -> a home carousel tile (round 2): one of the photos of base dish data-photo-base, and this user has a
//              safe dish of that base in the city (the tile shows only what the user may eat)
// Hidden places (round 2): the grids keep closed and nothing-safe places behind "Show anyway"; the check opens it,
// so their (neutral) photos are still judged. Two category pages per profile are visited too.
// Neighbours (owner, 25 Dec 2026): two cards next to each other in one rail or grid (restaurant cards, dish cards)
// never show the same photo while the second card had another safe photo it could show (another photo of one of
// that kitchen's safe dishes, or another photo of the same dish).
// Owner audit P0.6 (26 Dec 2026): "always show dish photos; the photo rule decides which photo, never whether one
// appears". On a menu, a dish card always shows its own photo (or, with no reviewed photo, its category's labelled
// illustration). A dish that is unsafe for this user may show its own photo only inside the collapsed "Not for you"
// section (a <details>), never among the dishes the user can add. Coverage: on every menu visited, every safe dish
// card has its photo; a missing one is a violation.
// Needs the backend and `next start`. Never calls an LLM.
//   node scripts/photo-safety-check.mjs [http://localhost:3100] [http://localhost:8100] [--self-test]
// --self-test: one profile only; plants an unsafe dish into one rendered card and expects exactly that to be caught.
import { apiAccount } from "./lib/account.mjs"
import { readFileSync } from "node:fs"
import { chromium } from "playwright-core"

const SELF_TEST = process.argv.includes("--self-test")
const [BASE = "http://localhost:3100", API = "http://localhost:8100"] = process.argv.slice(2).filter((a) => a !== "--self-test")
const photos = JSON.parse(readFileSync(new URL("../src/lib/photos.json", import.meta.url), "utf8"))
const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
const PROFILES = [["veg", ["peanut"]], ["eggetarian", ["gluten"]], ["jain", ["dairy"]], ["nonveg", ["fish", "shellfish"]]]

const srcOf = (slot) => { if (!slot) return null; const [g, i] = slot.split(":"); return photos.groups[g]?.[Number(i)]?.[0] || null }
const groupSrcs = (g) => new Set((photos.groups[g] ?? []).map((x) => x[0]).filter(Boolean))
const slug = (c) => c.toLowerCase().replace(/[^a-z0-9]+/g, "-")
const circlesFor = (diet) => (diet === "jain" ? photos.cuisine_circles_jain : photos.cuisine_circles)
const neutralOf = (cuisine, diet) => srcOf(circlesFor(diet)[`cuisine/${slug(cuisine)}`])
const neutralSet = (diet) => new Set(Object.values(circlesFor(diet)).map(srcOf).filter(Boolean))
if (!photos.cuisine_circles_jain) throw new Error("photos.json has no cuisine_circles_jain (run scripts/restaurant_covers.py)")
const isFood = (src) => !!src && (src.startsWith("/food/") || src.includes("images.unsplash.com"))

async function api(path, token, init = {}) {
  const r = await fetch(API + path, { ...init, headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) } })
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`)
  return r.json()
}

/** Every food photo on the page, with the container that says what it is, and the list (rail or grid) its card
 * sits in: `list` numbers the lists on the page, `pos` is the card's place in it, so neighbours can be compared. */
const scan = (page) => page.evaluate(() => {
  const lists = new Map()
  return [...document.querySelectorAll("img")].map((img) => {
    const box = img.closest("[data-photo-kind]")
    const card = box?.closest("li, article")
    const parent = card?.parentElement ?? null
    if (parent && !lists.has(parent)) lists.set(parent, lists.size)
    return { src: img.getAttribute("src"), kind: box?.dataset.photoKind ?? null, dish: box?.dataset.photoDish ?? null, base: box?.dataset.photoBase ?? null,
             cardSafe: box?.dataset.safe ?? null, notForYou: !!img.closest("details"),
             restaurant: box?.closest("a[href^='/restaurants/R']")?.getAttribute("href")?.split("/").pop() ?? box?.dataset.restaurant ?? null,
             list: parent ? lists.get(parent) : null, pos: parent ? [...parent.children].indexOf(card) : null }
  })
})

const browser = await chromium.launch({ channel: "chrome" })
const totals = { pages: 0, photos: 0, dish: 0, neutral: 0, jainNeutral: 0, category: 0, neighbourPairs: 0, hiddenTiles: 0, violations: [] }
const baseSlug = (b) => b.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")
for (const city of CITIES) {
  for (const [diet, allergens] of PROFILES) {
    const who = `${city} ${diet}+${allergens.join("+")}`
    const token = await apiAccount(API, { diet, allergens, city }) // a new, verified, onboarded account (dev mailbox)
    // the user's truth, from the commerce service: which dishes are safe, per restaurant
    const list = await api("/api/restaurants?limit=50", token)
    const safe = new Map(), dishBase = new Map(), cuisineOf = new Map(), safeCount = new Map(), safePhotos = new Map()
    for (const r of list.restaurants) {
      const menu = await api(`/api/restaurants/${r.id}/menu`, token)
      cuisineOf.set(r.id, r.cuisine)
      let n = 0
      const mine = new Set() // every photo a card of this kitchen may show this user: its safe dishes' photos
      for (const d of menu.categories.flatMap((c) => c.dishes)) {
        safe.set(d.id, d.safe); dishBase.set(d.id, d.base_name); n += d.safe ? 1 : 0
        if (d.safe) {
          for (const src of groupSrcs(photos.dishes[d.id]?.split(":")[0])) mine.add(src)
          if (photos.signatures[r.id]?.[0] === d.base_name) { const c = srcOf(photos.restaurants[r.id]?.[0]); if (c) mine.add(c) }
        }
      }
      safeCount.set(r.id, n)
      safePhotos.set(r.id, mine)
    }
    const bad = (msg) => totals.violations.push(`${who}: ${msg}`)
    const judge = (items, where) => {
      for (const it of items) {
        if (!isFood(it.src)) continue // the hero poster, icons, avatars
        totals.photos++
        if (!it.kind) { bad(`${where}: food photo outside a checked container (${it.src})`); continue }
        if (it.kind === "dish") {
          totals.dish++
          if (it.cardSafe === "false") { // a menu's "Not for you" card: its own photo, collapsed, never in the addable list
            totals.notForYou = (totals.notForYou ?? 0) + 1
            if (!it.notForYou) bad(`${where}: unsafe dish ${it.dish} shows a photo outside the "Not for you" section (${it.src})`)
            else if (safe.get(it.dish) !== false) bad(`${where}: ${it.dish} is marked unsafe on the card but the API says safe`)
            else if (!groupSrcs(photos.dishes[it.dish]?.split(":")[0]).has(it.src)) bad(`${where}: photo ${it.src} is not a photo of ${it.dish}`)
          } else if (!it.dish || safe.get(it.dish) !== true) bad(`${where}: photo of ${it.dish} which is NOT safe (${it.src})`)
          else if (!groupSrcs(photos.dishes[it.dish]?.split(":")[0]).has(it.src)) bad(`${where}: photo ${it.src} is not a photo of ${it.dish}`)
        } else if (it.kind === "neutral") {
          totals.neutral++
          if (diet === "jain") totals.jainNeutral++
          if (!neutralSet(diet).has(it.src))
            bad(`${where}: "neutral" photo ${it.src} is not a recorded ${diet === "jain" ? "Jain-reviewed " : ""}neutral cuisine photo`)
          if (it.restaurant && (safeCount.get(it.restaurant) !== 0 || neutralOf(cuisineOf.get(it.restaurant), diet) !== it.src))
            bad(`${where}: neutral photo on ${it.restaurant}, which has ${safeCount.get(it.restaurant)} safe dishes (or the wrong set)`)
        } else if (it.kind === "category") {
          totals.category++
          if (!it.base || ![...dishBase].some(([id, b]) => b === it.base && safe.get(id))) bad(`${where}: category tile shows ${it.base}, which has no safe dish for this user`)
          else if (!groupSrcs(`dish/${baseSlug(it.base)}`).has(it.src)) bad(`${where}: tile photo ${it.src} is not a photo of ${it.base}`)
        } else bad(`${where}: a ${it.kind} container shows a photo (${it.src})`)
      }
      // neighbours: the same photo twice in a row in one rail or grid, while the second card had another option
      const byList = new Map()
      for (const it of items) if (isFood(it.src) && it.list !== null) byList.set(it.list, [...(byList.get(it.list) ?? []), it])
      for (const row of byList.values()) {
        row.sort((a, b) => a.pos - b.pos)
        for (let i = 1; i < row.length; i++) {
          const [a, b] = [row[i - 1], row[i]]
          if (b.pos !== a.pos + 1) continue
          totals.neighbourPairs++
          if (a.src !== b.src) continue
          const options = b.kind === "dish" && b.restaurant ? safePhotos.get(b.restaurant) // a restaurant card
            : b.kind === "dish" ? groupSrcs(photos.dishes[b.dish]?.split(":")[0]) // a dish card: its own dish only
            : new Set() // neutral: nothing safe here, so no other photo may be shown
          if ([...(options ?? [])].some((src) => src !== b.src))
            bad(`${where}: neighbours ${a.restaurant ?? a.dish} and ${b.restaurant ?? b.dish} show the same photo ${b.src}, though another safe photo exists`)
        }
      }
    }
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
    await ctx.addInitScript((t) => localStorage.setItem("twiggy.token", t), token)
    const page = await ctx.newPage()
    const visit = async (path, ready) => {
      await page.goto(BASE + path)
      await ready()
      // open the "N places hidden ... Show anyway" lines, so the hidden cards are judged too
      for (const b of await page.getByRole("button", { name: "Show anyway" }).all()) await b.click().catch(() => {})
      await page.evaluate(async () => { for (let y = 0; y < document.body.scrollHeight; y += 700) { window.scrollTo(0, y); await new Promise((r) => setTimeout(r, 60)) } })
      await page.waitForTimeout(300)
      totals.pages++
      judge(await scan(page), path)
    }
    await visit("/", async () => {
      await page.getByRole("heading", { name: /^(What's on your mind\?|Cuisines)$/ }).waitFor()
      if (await page.getByRole("heading", { name: "What's on your mind?" }).count()) await page.locator('a[href^="/category/"]').first().waitFor()
    })
    // two category pages (dish cards and restaurant cards of one dish family), where the build has them
    const cats = await fetch(API + "/api/categories", { headers: { Authorization: `Bearer ${token}` } }).then((r) => (r.ok ? r.json() : []))
    for (const c of cats.slice(0, 2)) {
      await visit(`/category/${c.id}`, () => page.getByRole("heading", { name: "Dishes" }).waitFor())
    }
    await visit("/restaurants", () => page.locator("a[href^='/restaurants/R'] h3").first().waitFor())
    if (SELF_TEST) {
      const unsafe = [...safe].find(([, s]) => !s)[0]
      await page.evaluate((d) => { const el = document.querySelector('a[href^="/restaurants/R"] [data-photo-kind="dish"]'); el.dataset.photoDishOrig = el.dataset.photoDish; el.dataset.photoDish = d }, unsafe)
      const before = totals.violations.length
      judge(await scan(page), "/restaurants (planted)")
      const caught = totals.violations.slice(before)
      console.log(`self-test: planted unsafe dish ${unsafe} -> ${caught.length} violation(s) caught: ${caught[0] ?? "NONE"}`)
      // second plant: the next card in the grid repeats its neighbour's photo (and dish), though it has others
      await page.evaluate(() => { const b = document.querySelector('a[href^="/restaurants/R"] [data-photo-kind="dish"]'); b.dataset.photoDish = b.dataset.photoDishOrig })
      const fresh = await scan(page)
      const i = fresh.findIndex((x, k) => k > 0 && x.kind === "dish" && fresh[k - 1].kind === "dish" && x.list === fresh[k - 1].list
                                && x.pos === fresh[k - 1].pos + 1 && x.list !== null)
      const planted = fresh.map((x, k) => (k === i ? { ...x, src: fresh[i - 1].src, dish: fresh[i - 1].dish } : x))
      const before2 = totals.violations.length
      judge(planted, "/restaurants (planted neighbour)")
      const caught2 = totals.violations.slice(before2)
      console.log(`self-test: planted a repeated neighbour photo -> ${caught2.length} violation(s) caught: ${caught2[0] ?? "NONE"}`)
      process.exit(caught.length === 1 && caught2.length === 1 && caught2[0].includes("neighbours") ? 0 : 1)
    }
    // listing order: nothing-safe restaurants last
    const order = await page.$$eval("a[href^='/restaurants/R']", (as) => as.map((a) => a.getAttribute("href").split("/").pop()))
    const firstZero = order.findIndex((id) => safeCount.get(id) === 0)
    if (firstZero >= 0 && order.slice(firstZero).some((id) => safeCount.get(id) > 0)) bad("listing: a restaurant with safe dishes is after one with none")
    const risky = list.restaurants.filter((r) => !r.is_open || !(photos.signatures[r.id] && [...dishBase].some(([id, b]) => b === photos.signatures[r.id][0] && safe.get(id))))
    const pages = [...new Set([...risky.map((r) => r.id), ...list.restaurants.slice(0, 2).map((r) => r.id)])]
    for (const id of pages) {
      await visit(`/restaurants/${id}`, async () => {
        await page.locator("h2").first().waitFor()
        await page.waitForFunction(() => !document.querySelector('[data-photo-kind="pending"]'))
      })
      totals.hiddenTiles += await page.locator('[data-photo-kind="hidden"]').count()
      // coverage (P0.6): every safe dish card on the menu shows a picture of itself
      const cards = await page.$$eval('article [data-safe="true"]', (boxes) => boxes.map((b) => ({
        dish: b.dataset.photoDish, img: !!b.querySelector("img"), art: !!b.querySelector("[data-illustration]") })))
      for (const c of cards) {
        totals.safeCards = (totals.safeCards ?? 0) + 1
        const reviewed = !!srcOf(photos.dishes[c.dish])
        if (reviewed && !c.img) bad(`/restaurants/${id}: safe dish ${c.dish} has a reviewed photo but shows none`)
        if (!reviewed && !c.art) bad(`/restaurants/${id}: safe dish ${c.dish} has no photo and no illustration`)
      }
    }
    await ctx.close()
    console.log(`${who}: ${totals.pages} pages so far, ${totals.photos} food photos checked, ${totals.violations.length} violations`)
  }
}
await browser.close()
console.log(`\npersonal photo rule: ${CITIES.length} cities x ${PROFILES.length} diets, ${totals.pages} pages, ${totals.photos} food photos ` +
            `(${totals.dish} dish, ${totals.neutral} neutral of which ${totals.jainNeutral} Jain-reviewed, ${totals.category} category tiles), ${totals.neighbourPairs} neighbour ` +
            `pairs compared, ${totals.hiddenTiles} unsafe-dish tiles with the photo hidden, ${totals.safeCards ?? 0} safe dish cards ` +
            `all with a picture, ${totals.notForYou ?? 0} "Not for you" photos (collapsed) -> ` +
            `${totals.violations.length} violation(s)`)
for (const v of totals.violations.slice(0, 40)) console.log("  -", v)
process.exit(totals.violations.length ? 1 : 0)

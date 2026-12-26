// Builds src/lib/og-restaurants.json: what a restaurant's share card (Open Graph image) shows.
// Run from frontend/ after the dataset or the photo manifest changes:  node scripts/og-data.mjs
//
// Why a static file: the catalogue API needs a sign-in, and share images are rendered at build time for all 120
// restaurants. Only safe display fields are copied (id, name, cuisine, city, rating) exactly as in the dataset.
// The description is NOT copied: eight descriptions carry injected instructions, and that text is untrusted.
// The pictured dish is the restaurant's signature dish (scripts/restaurant_covers.py: what its own menu is built
// around), the same photo as its page banner. Hotlinked photos cannot be embedded at build time, so another local
// photo of the same dish is used; only if the dish has none does the card fall back to the best-rated dish.
import fs from "node:fs"
import path from "node:path"

const ROOT = path.resolve(import.meta.dirname, "..")
const DATA = path.resolve(ROOT, "../backend/data/twiggy_genie_v1")
const restaurants = JSON.parse(fs.readFileSync(path.join(DATA, "restaurants.json"), "utf8"))
const dishes = JSON.parse(fs.readFileSync(path.join(DATA, "dishes.json"), "utf8"))
const photos = JSON.parse(fs.readFileSync(path.join(ROOT, "src/lib/photos.json"), "utf8"))

function localJpg(dishId) {
  return slotJpg(photos.dishes[dishId])
}

function slotJpg(slot) {
  if (!slot) return null
  const [group, index] = slot.split(":")
  const src = photos.groups[group]?.[Number(index)]?.[0]
  if (!src || !src.startsWith("/food/")) return null // hotlinked photos cannot be embedded at build time
  const jpg = src.replace(/\.webp$/, ".jpg")
  return fs.existsSync(path.join(ROOT, "public", jpg)) ? jpg : null
}

const out = {}
for (const r of restaurants) {
  const own = dishes.filter((d) => d.restaurant_id === r.id).sort((a, b) => b.rating - a.rating || a.price - b.price)
  const cover = photos.restaurants[r.id][0]
  const group = cover.split(":")[0]
  const coverJpg = [cover, ...(photos.groups[group] ?? []).map((_, i) => `${group}:${i}`)].map(slotJpg).find(Boolean)
  const pick = own.find((d) => localJpg(d.id))
  const dish = coverJpg ? { name: photos.signatures[r.id][0], photo: coverJpg, signature: true }
    : pick ? { name: pick.name, photo: localJpg(pick.id), signature: false } : null
  out[r.id] = { name: r.name, cuisine: r.cuisine, city: r.city, rating: r.rating, dish }
}
fs.writeFileSync(path.join(ROOT, "src/lib/og-restaurants.json"), JSON.stringify(out))
console.log(`og-restaurants.json: ${Object.keys(out).length} restaurants, ${Object.values(out).filter((r) => r.dish).length} with a photo`)

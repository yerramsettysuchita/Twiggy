// The owner-generated illustrations (the asset list in the design notes) -> web sizes, plus the paper grain tile.
//   node scripts/build-illustrations.mjs
// Reads design-assets/illustrations/*.png, writes AVIF and WebP into public/art/ at the sizes each kind is shown at
// (2x for sharp phones), and writes src/lib/art-manifest.json, which the components read: an image listed there is
// shown, anything missing falls back to its original SVG placeholder. Also bakes public/art/paper.webp (a few KB).
import { existsSync, mkdirSync, readdirSync, statSync, writeFileSync } from "node:fs"
import sharp from "sharp"

const SRC = "../design-assets/illustrations"
const OUT = "public/art"
mkdirSync(OUT, { recursive: true })

// widths per kind: the largest is about 2x the biggest CSS size the image is drawn at
const KINDS = [
  { match: /^hero-thali$/, widths: [480, 960], square: true },
  { match: /^eating-scene$/, widths: [800, 1600] },
  { match: /^icon-[a-z-]+$/, widths: [128, 256], square: true },
  { match: /^spot-[a-z0-9-]+$/, widths: [400, 800] },
]

const manifest = {}
for (const file of existsSync(SRC) ? readdirSync(SRC).filter((f) => f.endsWith(".png")).sort() : []) {
  const name = file.replace(/\.png$/, "")
  const kind = KINDS.find((k) => k.match.test(name))
  if (!kind) { console.log(`skipped ${file}: not a name from the asset list in the design notes`); continue }
  const img = sharp(`${SRC}/${file}`)
  const meta = await img.metadata()
  if (kind.square && meta.width !== meta.height) console.log(`warning: ${file} is ${meta.width}x${meta.height}, expected square`)
  for (const w of kind.widths) {
    const r = img.clone().resize({ width: w })
    await r.clone().avif({ quality: 52, effort: 6 }).toFile(`${OUT}/${name}-${w}.avif`)
    await r.clone().webp({ quality: 80, alphaQuality: 90 }).toFile(`${OUT}/${name}-${w}.webp`)
  }
  manifest[name] = { widths: kind.widths, ratio: +(meta.width / meta.height).toFixed(4) }
  const kb = Math.round(statSync(`${OUT}/${name}-${kind.widths[0]}.avif`).size / 1024)
  console.log(`${file}: ${kind.widths.join(", ")} px (smallest AVIF ${kb} KB)`)
}
writeFileSync("src/lib/art-manifest.json", JSON.stringify({ _about: "written by scripts/build-illustrations.mjs: owner-generated art that exists", art: manifest }, null, 2) + "\n")

// paper grain: fractal noise in tamarind ink at a few percent alpha, seamless (stitchTiles)
const grain = `<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128">
  <filter id="n"><feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" stitchTiles="stitch" seed="7"/>
    <feColorMatrix values="0 0 0 0 0.43  0 0 0 0 0.25  0 0 0 0 0.13  0 0 0 0.11 0"/></filter>
  <rect width="128" height="128" filter="url(#n)"/></svg>`
await sharp(Buffer.from(grain)).webp({ quality: 50, alphaQuality: 40 }).toFile(`${OUT}/paper.webp`)
console.log(`paper.webp ${(statSync(`${OUT}/paper.webp`).size / 1024).toFixed(1)} KB; ${Object.keys(manifest).length} illustrations in the manifest`)

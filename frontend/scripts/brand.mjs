// Builds every Twiggy brand asset from one source, so the logo, icons, splash screens and the in-app logo never
// drift apart. Run from frontend/:  node scripts/brand.mjs
//
// Wordmark: "twiggy" set in Inter Display Bold (SIL Open Font License, which allows use in a logo), converted to
// outlines with opentype.js, tracked -3 %, and the dot of the "i" replaced by Twiggy's leaf. Symbol: a bowl with
// a sprig rising out of it (food + "twig"). Both are original drawings; no other brand's mark is used.
//
// Outputs
//   public/brand/   wordmark.svg, wordmark-white.svg, symbol.svg, symbol-white.svg, app-icon.svg, lockup.svg
//   public/icons/   icon.svg, icon-192.png, icon-512.png, maskable-192.png, maskable-512.png, apple-touch-icon.png
//   public/favicon.ico (16, 32, 48 px, PNG-in-ICO)
//   public/splash/  iOS launch images (apple-touch-startup-image), one per device class
//   src/components/brand/paths.ts   path data for the in-app <Logo /> (inline SVG, no request)
import fs from "node:fs"
import path from "node:path"
import opentype from "opentype.js"
import sharp from "sharp"

const ROOT = path.resolve(import.meta.dirname, "..")
const out = (p) => path.join(ROOT, p)
const INK = "#1D1D1F"
const ORANGE = "#C4420E" // the one accent: 5.0:1 on white, AA for text and for white text on it
const ORANGE_LIGHT = "#E2551A" // app-icon gradient top only (decoration, never text)

/** A leaf from base (bx, by) to tip (tx, ty): two cubic curves, widest at about 40 % of its length. */
function leaf(bx, by, tx, ty, wf = 0.36) {
  const dx = tx - bx, dy = ty - by, len = Math.hypot(dx, dy), nx = -dy / len, ny = dx / len, w = len * wf
  const p = (t, s) => `${(bx + dx * t + nx * w * s).toFixed(1)} ${(by + dy * t + ny * w * s).toFixed(1)}`
  return `M${bx.toFixed(1)} ${by.toFixed(1)}C${p(0.25, 1.05)} ${p(0.7, 0.85)} ${tx.toFixed(1)} ${ty.toFixed(1)}`
    + `C${p(0.7, -0.85)} ${p(0.25, -1.05)} ${bx.toFixed(1)} ${by.toFixed(1)}Z`
}

// ---------- wordmark ----------
const font = opentype.loadSync(out("assets/brand/InterDisplay-Bold.ttf"))
const SIZE = 100, TRACK = -0.03 * SIZE
let x = 0
const glyphPaths = []
let dot = null
for (const ch of "twiggy") {
  const g = font.charToGlyph(ch)
  const p = g.getPath(x, 0, SIZE)
  if (ch === "i") {
    // split into contours and drop the highest one (the dot): the leaf takes its place
    const contours = []
    let cur = []
    for (const c of p.commands) { cur.push(c); if (c.type === "Z") { contours.push(cur); cur = [] } }
    const top = (s) => Math.min(...s.filter((c) => "y" in c).map((c) => c.y))
    contours.sort((a, b) => top(a) - top(b))
    const d = contours.shift()
    const xs = d.filter((c) => "x" in c).map((c) => c.x), ys = d.filter((c) => "y" in c).map((c) => c.y)
    dot = { cx: (Math.min(...xs) + Math.max(...xs)) / 2, cy: (Math.min(...ys) + Math.max(...ys)) / 2, w: Math.max(...xs) - Math.min(...xs) }
    const np = new opentype.Path()
    np.commands = contours.flat()
    glyphPaths.push(np.toPathData(2))
  } else glyphPaths.push(p.toPathData(2))
  x += (g.advanceWidth * SIZE) / font.unitsPerEm + TRACK
}
const letters = glyphPaths.join("")
const { cx, cy, w } = dot
const wordLeaf = leaf(cx - w * 0.42, cy + w * 0.78, cx + w * 1.02, cy - w * 0.5, 0.34)
// tight box: ascender of "t" / leaf tip to the descender of "g" and "y"
const bbox = (() => {
  const all = new opentype.Path()
  for (const ch of ["t"]) all.extend(font.charToGlyph(ch).getPath(0, 0, SIZE))
  const desc = font.charToGlyph("g").getPath(0, 0, SIZE).getBoundingBox()
  const top = Math.min(all.getBoundingBox().y1, cy - w * 0.7 - w * 0.25)
  return { x: -1, y: Math.floor(top - 1), w: Math.ceil(x - TRACK + 2), h: Math.ceil(desc.y2 - top + 2) }
})()
const VB = `${bbox.x} ${bbox.y} ${bbox.w} ${bbox.h}`
const wordmark = (ink, accent) =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${VB}" role="img" aria-label="Twiggy"><path fill="${ink}" d="${letters}"/><path fill="${accent}" d="${wordLeaf}"/></svg>\n`

// ---------- symbol (512 grid) ----------
const BOWL = "M96 286H416C416 372 344 428 256 428C168 428 96 372 96 286Z"
const STEM = "M256 270C256 230 261 194 274 162"
const LEAF_R = leaf(270, 172, 388, 88, 0.36)
const LEAF_L = leaf(255, 226, 158, 180, 0.38)
const symbolArt = (fill) =>
  `<path fill="${fill}" d="${BOWL}"/><path fill="none" stroke="${fill}" stroke-width="22" stroke-linecap="round" d="${STEM}"/>`
  + `<path fill="${fill}" d="${LEAF_R}"/><path fill="${fill}" d="${LEAF_L}"/>`
const svg512 = (inner, extra = "") => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"${extra}>${inner}</svg>\n`
const GRAD = `<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${ORANGE_LIGHT}"/><stop offset="1" stop-color="${ORANGE}"/></linearGradient></defs>`
/** scale the symbol around the centre: the maskable icon keeps it inside the 80 % safe circle */
const scaled = (s, fill) => `<g transform="translate(256 256) scale(${s}) translate(-256 -258)">${symbolArt(fill)}</g>`
const appIcon = (rx) => svg512(`${GRAD}<rect width="512" height="512" rx="${rx}" fill="url(#g)"/>${scaled(0.78, "#FFFFFF")}`)

// ---------- write SVGs ----------
fs.mkdirSync(out("public/brand"), { recursive: true })
fs.writeFileSync(out("public/brand/wordmark.svg"), wordmark(INK, ORANGE))
fs.writeFileSync(out("public/brand/wordmark-white.svg"), wordmark("#FFFFFF", "#FFFFFF"))
fs.writeFileSync(out("public/brand/symbol.svg"), svg512(symbolArt(ORANGE), ' role="img" aria-label="Twiggy"'))
fs.writeFileSync(out("public/brand/symbol-white.svg"), svg512(symbolArt("#FFFFFF"), ' role="img" aria-label="Twiggy"'))
fs.writeFileSync(out("public/brand/app-icon.svg"), appIcon(112))
fs.writeFileSync(out("public/icons/icon.svg"), appIcon(112))
{
  // lockup: app icon + wordmark, baseline aligned; icon height = 1.25 x cap height of the wordmark
  const ih = bbox.h * 0.92, gap = ih * 0.28, W = ih + gap + bbox.w
  fs.writeFileSync(out("public/brand/lockup.svg"),
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W.toFixed(1)} ${bbox.h}" role="img" aria-label="Twiggy">`
    + `<svg x="0" y="${((bbox.h - ih) / 2).toFixed(1)}" width="${ih.toFixed(1)}" height="${ih.toFixed(1)}" viewBox="0 0 512 512">${GRAD}<rect width="512" height="512" rx="112" fill="url(#g)"/>${scaled(0.78, "#FFFFFF")}</svg>`
    + `<svg x="${(ih + gap).toFixed(1)}" y="0" width="${bbox.w}" height="${bbox.h}" viewBox="${VB}"><path fill="${INK}" d="${letters}"/><path fill="${ORANGE}" d="${wordLeaf}"/></svg></svg>\n`)
}

// ---------- PNG icons ----------
const png = (svg, size, file) => sharp(Buffer.from(svg), { density: 384 }).resize(size, size).png({ compressionLevel: 9 }).toFile(out(file))
const fullBleed = (s) => svg512(`${GRAD}<rect width="512" height="512" fill="url(#g)"/>${scaled(s, "#FFFFFF")}`)
await png(appIcon(112), 192, "public/icons/icon-192.png")
await png(appIcon(112), 512, "public/icons/icon-512.png")
await png(fullBleed(0.62), 192, "public/icons/maskable-192.png") // 0.62: whole symbol inside the 80 % safe circle
await png(fullBleed(0.62), 512, "public/icons/maskable-512.png")
await png(fullBleed(0.74), 180, "public/icons/apple-touch-icon.png") // iOS rounds the corners itself

// favicon.ico: PNG images inside an ICO container (supported by every current browser)
{
  const sizes = [16, 32, 48]
  // at 16 px the stem and small leaf blur; the favicon is the bowl and the big leaf only, a little larger
  const fav = svg512(`${GRAD}<rect width="512" height="512" rx="112" fill="url(#g)"/><g transform="translate(256 256) scale(0.86) translate(-256 -262)"><path fill="#fff" d="${BOWL}"/><path fill="#fff" d="${leaf(250, 262, 392, 96, 0.4)}"/></g>`)
  const imgs = await Promise.all(sizes.map((s) => sharp(Buffer.from(fav), { density: 384 }).resize(s, s).png().toBuffer()))
  const header = Buffer.alloc(6 + 16 * sizes.length)
  header.writeUInt16LE(0, 0); header.writeUInt16LE(1, 2); header.writeUInt16LE(sizes.length, 4)
  let offset = header.length
  sizes.forEach((s, i) => {
    const e = 6 + 16 * i
    header.writeUInt8(s, e); header.writeUInt8(s, e + 1); header.writeUInt8(0, e + 2); header.writeUInt8(0, e + 3)
    header.writeUInt16LE(1, e + 4); header.writeUInt16LE(32, e + 6)
    header.writeUInt32LE(imgs[i].length, e + 8); header.writeUInt32LE(offset, e + 12)
    offset += imgs[i].length
  })
  fs.writeFileSync(out("public/favicon.ico"), Buffer.concat([header, ...imgs]))
  fs.writeFileSync(out("public/icons/favicon.svg"), fav)
}

// ---------- iOS launch images ----------
// [css width, css height, device pixel ratio]: every current iPhone and iPad class, portrait
export const SPLASH = [
  [430, 932, 3], [393, 852, 3], [428, 926, 3], [390, 844, 3], [375, 812, 3], [414, 896, 2], [414, 896, 3],
  [375, 667, 2], [1024, 1366, 2], [834, 1194, 2], [820, 1180, 2], [810, 1080, 2], [744, 1133, 2],
]
fs.mkdirSync(out("public/splash"), { recursive: true })
for (const [cw, ch, dpr] of SPLASH) {
  const W = cw * dpr, H = ch * dpr, icon = Math.round(Math.min(W, H) * 0.24), wmW = Math.round(icon * 1.55)
  const wmH = Math.round((wmW * bbox.h) / bbox.w)
  const iconPng = await sharp(Buffer.from(appIcon(112)), { density: 384 }).resize(icon, icon).png().toBuffer()
  const wmPng = await sharp(Buffer.from(wordmark(INK, ORANGE)), { density: 600 }).resize({ width: wmW }).png().toBuffer()
  const top = Math.round(H / 2 - (icon + icon * 0.3 + wmH) / 2)
  await sharp({ create: { width: W, height: H, channels: 3, background: "#FFFFFF" } })
    .composite([{ input: iconPng, left: Math.round((W - icon) / 2), top }, { input: wmPng, left: Math.round((W - wmW) / 2), top: Math.round(top + icon * 1.3) }])
    .png({ compressionLevel: 9, palette: true }).toFile(out(`public/splash/launch-${W}x${H}.png`))
}

// ---------- in-app logo path data ----------
fs.mkdirSync(out("src/components/brand"), { recursive: true })
fs.writeFileSync(out("src/components/brand/paths.ts"),
  `// Generated by scripts/brand.mjs: do not edit by hand.\n`
  + `export const WORDMARK_VIEWBOX = ${JSON.stringify(VB)}\n`
  + `export const WORDMARK_LETTERS = ${JSON.stringify(letters)}\n`
  + `export const WORDMARK_LEAF = ${JSON.stringify(wordLeaf)}\n`
  + `export const SYMBOL = ${JSON.stringify({ bowl: BOWL, stem: STEM, leafRight: LEAF_R, leafLeft: LEAF_L })}\n`
  + `export const SPLASH = ${JSON.stringify(SPLASH)}\n`)
console.log(`brand assets written: wordmark ${VB}, ${SPLASH.length} launch images`)

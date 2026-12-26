// Builds the PWA icons from public/icons/icon.svg (run once: node scripts/make-icons.mjs).
// "maskable" keeps the mark inside the 80 % safe zone that Android may crop to a circle.
import sharp from "sharp"
import { readFileSync } from "node:fs"

const svg = readFileSync("public/icons/icon.svg")
const out = "public/icons/"
for (const size of [192, 512]) await sharp(svg).resize(size, size).png().toFile(`${out}icon-${size}.png`)
await sharp(svg).resize(180, 180).png().toFile(`${out}apple-touch-icon.png`)
const inner = await sharp(svg).resize(410, 410).png().toBuffer()
await sharp({ create: { width: 512, height: 512, channels: 4, background: "#B5500B" } })
  .composite([{ input: inner, gravity: "center" }]).png().toFile(`${out}maskable-512.png`)
console.log("icons written")

/**
 * Shared pieces for the Open Graph share images (1200 x 630), rendered by next/og on first request and then cached
 * by the CDN (next/og sends long-lived cache headers).
 *
 * Production-safe file access (Vercel functions only contain files the build can trace):
 *  - fonts are read with literal paths, which the build traces into the function (the pattern in Next's docs);
 *  - photos are fetched over HTTP from this site's own public folder (served by the CDN, not the function);
 *  - the logo is drawn inline from the generated path data, so it needs no file at all.
 */
import fs from "node:fs/promises"
import path from "node:path"
import { SYMBOL, WORDMARK_LEAF, WORDMARK_LETTERS, WORDMARK_VIEWBOX } from "@/components/brand/paths"

export const OG_SIZE = { width: 1200, height: 630 }
export const OG_INK = "#2B2118"
export const OG_INK_2 = "#6A5A49"
export const OG_ORANGE = "#C4420E"

export async function ogFonts() {
  const [semi, bold] = await Promise.all([
    fs.readFile(path.join(process.cwd(), "assets/brand/InterDisplay-SemiBold.ttf")),
    fs.readFile(path.join(process.cwd(), "assets/brand/InterDisplay-Bold.ttf")),
  ])
  return [
    { name: "Inter Display", data: semi, weight: 600 as const, style: "normal" as const },
    { name: "Inter Display", data: bold, weight: 700 as const, style: "normal" as const },
  ]
}

function siteUrl() {
  if (process.env.NEXT_PUBLIC_SITE_URL) return process.env.NEXT_PUBLIC_SITE_URL
  if (process.env.VERCEL_URL) return `https://${process.env.VERCEL_URL}`
  return "http://localhost:3000"
}

/** A photo from public/, fetched from this site and embedded as a data URI; null if unavailable. */
export async function photoDataUri(publicPath: string): Promise<string | null> {
  try {
    const res = await fetch(new URL(publicPath, siteUrl()))
    if (!res.ok) return null
    const buf = Buffer.from(await res.arrayBuffer())
    return `data:${res.headers.get("content-type") ?? "image/jpeg"};base64,${buf.toString("base64")}`
  } catch {
    return null
  }
}

/** The lockup (app icon + wordmark), drawn inline for next/og. Height in px. */
export function OgLogo({ height }: { height: number }) {
  const [, , vbw, vbh] = WORDMARK_VIEWBOX.split(" ").map(Number)
  const icon = height
  const wordH = height * 0.86
  return (
    <div style={{ display: "flex", alignItems: "center" }}>
      <svg width={icon} height={icon} viewBox="0 0 512 512">
        <rect width="512" height="512" rx="112" fill={OG_ORANGE} />
        <g transform="translate(256 256) scale(0.78) translate(-256 -258)">
          <path fill="#fff" d={SYMBOL.bowl} />
          <path fill="none" stroke="#fff" strokeWidth={22} strokeLinecap="round" d={SYMBOL.stem} />
          <path fill="#fff" d={SYMBOL.leafRight} />
          <path fill="#fff" d={SYMBOL.leafLeft} />
        </g>
      </svg>
      <svg width={(wordH * vbw) / vbh} height={wordH} viewBox={WORDMARK_VIEWBOX} style={{ marginLeft: height * 0.28 }}>
        <path fill={OG_INK} d={WORDMARK_LETTERS} />
        <path fill={OG_ORANGE} d={WORDMARK_LEAF} />
      </svg>
    </div>
  )
}

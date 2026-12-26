/**
 * Owner-generated illustrations (the asset list in the design notes). scripts/build-illustrations.mjs turns each PNG into AVIF
 * and WebP sizes in public/art/ and lists it in art-manifest.json. <Art> shows the picture when it exists, and
 * otherwise the original SVG placeholder it is given, so a missing file never breaks a page.
 */
import { preload } from "react-dom"
import manifest from "@/lib/art-manifest.json"

type Entry = { widths: number[]; ratio: number }
const ART = (manifest as { art: Record<string, Entry> }).art

export const hasArt = (name: string) => name in ART

const srcSet = (name: string, widths: number[], ext: "avif" | "webp") => widths.map((w) => `/art/${name}-${w}.${ext} ${w}w`).join(", ")

export function Art({ name, alt, sizes, className, priority = false, fallback }: {
  name: string; alt: string; sizes: string; className?: string; priority?: boolean; fallback: React.ReactNode
}) {
  const a = ART[name]
  if (!a) return <>{fallback}</>
  const [small, large] = [a.widths[0], a.widths.at(-1)!]
  // the hero is the page's largest paint: preload the exact candidate the browser will pick (AVIF)
  if (priority) preload(`/art/${name}-${large}.avif`, { as: "image", fetchPriority: "high", imageSrcSet: srcSet(name, a.widths, "avif"), imageSizes: sizes, type: "image/avif" })
  return (
    <picture>
      <source type="image/avif" srcSet={srcSet(name, a.widths, "avif")} sizes={sizes} />
      <img src={`/art/${name}-${small}.webp`} srcSet={srcSet(name, a.widths, "webp")} sizes={sizes} alt={alt}
           width={small} height={Math.round(small / a.ratio)} className={className}
           loading={priority ? "eager" : "lazy"} fetchPriority={priority ? "high" : "auto"} decoding={priority ? "sync" : "async"} />
    </picture>
  )
}

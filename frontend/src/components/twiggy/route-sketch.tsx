/**
 * Route sketch: the delivery route drawn as a small SVG straight from the order data (the stored route, the
 * restaurant, home and the rider), with no tiles and no map library. It paints as soon as the order arrives, so
 * the tracking page shows something true at once; the live Leaflet map (track-map.tsx) fades in over it only
 * after its OpenStreetMap tiles have loaded, and if the tiles never load (offline, tile server down) the sketch
 * simply stays.
 *
 * Why an <img> with an SVG data URL and not inline <svg>: browsers count images and text as the page's main
 * content (Largest Contentful Paint), not inline SVG. As an image the sketch is the page's largest paint, which
 * is honest: it is the route the user came to see, drawn from real data, not a placeholder.
 *
 * Projection: equirectangular with the longitude scaled by cos(latitude), which is exact enough at city scale
 * (the whole route is under 15 km). Two shapes are drawn, 4:3 for phones and 16:9 from the sm breakpoint, so the
 * route is fitted to the box it is shown in instead of being cropped.
 */
type Point = { lat: number; lng: number }

export const ACCENT = "#C4420E"
export const INK = "#2B2118"
/** The part of the route still ahead: solid, muted (owner audit P0.4: a solid line, never dots or dashes). */
export const AHEAD = "#9C948A"
/** A rider on a two-wheeler (Lucide "bike", ISC licence), white on the accent disc; it moves with the status. */
export const RIDER_PATHS = ["M5.5 17.5m-3.5 0a3.5 3.5 0 1 0 7 0a3.5 3.5 0 1 0 -7 0",
  "M18.5 17.5m-3.5 0a3.5 3.5 0 1 0 7 0a3.5 3.5 0 1 0 -7 0", "M15 6m-1 0a1 1 0 1 0 2 0a1 1 0 1 0 -2 0",
  "M12 17.5V14l-3-3 4-3 2 3h2"]
export const riderSvg = (size: number) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.2" ` +
  `stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${RIDER_PATHS.map((d) => `<path d="${d}"/>`).join("")}</svg>`

/** The route cut at `progress` (0..1) of its length: [ridden part, the rest]. Shared with the Leaflet map. */
export function split(line: number[][], progress: number): [number[][], number[][]] {
  if (line.length < 2) return [[], line]
  const seg: number[] = []
  let total = 0
  for (let i = 1; i < line.length; i++) {
    const d = Math.hypot(line[i][0] - line[i - 1][0], (line[i][1] - line[i - 1][1]) * Math.cos((line[i][0] * Math.PI) / 180))
    seg.push(d)
    total += d
  }
  let left = Math.max(0, Math.min(1, progress)) * total
  for (let i = 0; i < seg.length; i++) {
    if (left <= seg[i]) {
      const f = seg[i] ? left / seg[i] : 0
      const cut = [line[i][0] + (line[i + 1][0] - line[i][0]) * f, line[i][1] + (line[i + 1][1] - line[i][1]) * f]
      return [[...line.slice(0, i + 1), cut], [cut, ...line.slice(i + 1)]]
    }
    left -= seg[i]
  }
  return [line, [line[line.length - 1]]]
}

const STORE_PATH = "M4 10v10h16V10M3 10l2-6h14l2 6M9 20v-6h6v6"
const HOME_PATH = "M3 11l9-7 9 7M5 10v10h14V10"

function pin(x: number, y: number, bg: string, fg: string, ring: string, path: string, label: string) {
  const w = label.length * 7 + 16
  return `<g transform="translate(${x.toFixed(1)} ${y.toFixed(1)})">` +
    `<circle r="18" fill="${bg}" stroke="${ring}" stroke-width="3"/>` +
    `<path d="${path}" transform="translate(-8 -8) scale(.6667)" fill="none" stroke="${fg}" stroke-width="3.6" ` +
    `stroke-linecap="round" stroke-linejoin="round"/>` +
    `<rect x="${-w / 2}" y="24" width="${w}" height="20" rx="10" fill="#fff" opacity=".96"/>` +
    `<text y="38" text-anchor="middle" font-family="-apple-system,system-ui,sans-serif" font-size="12" font-weight="600" ` +
    `fill="${INK}">${label}</text></g>`
}

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)

/** The SVG text for one box size (css pixels). Exported for the unit check in scripts. */
export function sketchSvg(w: number, h: number, route: number[][], restaurant: Point, home: Point,
                          rider: (Point & { progress?: number }) | null, initials: string, delivered: boolean) {
  const line = route.length >= 2 ? route : [[restaurant.lat, restaurant.lng], [home.lat, home.lng]]
  const pts = [...line, [restaurant.lat, restaurant.lng], [home.lat, home.lng]]
  const k = Math.cos((pts.reduce((s, p) => s + p[0], 0) / pts.length) * Math.PI / 180)
  const xs = pts.map((p) => p[1] * k)
  const ys = pts.map((p) => -p[0])
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  const pad = 34 + 26 // the map's fitBounds padding plus half a pin and its label
  const s = Math.min((w - 2 * pad) / Math.max(x1 - x0, 1e-6), (h - 2 * pad) / Math.max(y1 - y0, 1e-6))
  const ox = (w - (x1 - x0) * s) / 2
  const oy = (h - (y1 - y0) * s) / 2
  const at = (p: number[]) => [ox + (p[1] * k - x0) * s, oy + (-p[0] - y0) * s]
  const poly = (l: number[][]) => l.map((p) => at(p).map((v) => v.toFixed(1)).join(",")).join(" ")

  const [done, rest] = split(line, rider?.progress ?? (delivered ? 1 : 0))
  const [rx, ry] = at([restaurant.lat, restaurant.lng])
  const [hx, hy] = at([home.lat, home.lng])
  let riderMark = ""
  if (rider) {
    const [px, py] = at([rider.lat, rider.lng])
    riderMark = `<g transform="translate(${px.toFixed(1)} ${py.toFixed(1)})" aria-label="${esc(initials || "Rider")}">` +
      `<circle r="23" fill="${ACCENT}" opacity=".18"/><circle r="19" fill="${ACCENT}" stroke="#fff" stroke-width="3"/>` +
      `<g transform="translate(-10 -10)">${riderSvg(20)}</g></g>`
  }
  // a faint dot grid says "sketch", not "map": there are no streets here, only the route itself
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">` +
    `<defs><pattern id="g" width="21" height="21" patternUnits="userSpaceOnUse"><circle cx="1.5" cy="1.5" r="1.1" fill="#D9D9DE"/></pattern></defs>` +
    `<rect width="${w}" height="${h}" fill="#F6EFE2"/><rect width="${w}" height="${h}" fill="url(#g)"/>` +
    `<polyline points="${poly(line)}" fill="none" stroke="#fff" stroke-width="9" stroke-linecap="round" stroke-linejoin="round" opacity=".95"/>` +
    `<polyline points="${poly(rest)}" fill="none" stroke="${AHEAD}" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>` +
    (done.length >= 2 ? `<polyline points="${poly(done)}" fill="none" stroke="${ACCENT}" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>` : "") +
    pin(rx, ry, "#fff", INK, INK, STORE_PATH, "Restaurant") + pin(hx, hy, INK, "#fff", "#fff", HOME_PATH, "Home") + riderMark +
    `</svg>`
}

const url = (svg: string) => `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`

export function RouteSketch({ route, restaurant, home, rider, riderInitials = "", delivered = false, label }: {
  route: number[][]
  restaurant: Point
  home: Point
  rider?: (Point & { progress?: number }) | null
  riderInitials?: string
  delivered?: boolean
  /** The accessible name while the sketch is what the user sees; "" once the live map covers it. */
  label: string
}) {
  const r = rider ?? null
  return (
    <picture>
      <source media="(min-width: 640px)" srcSet={url(sketchSvg(800, 450, route, restaurant, home, r, riderInitials, delivered))} />
      {/* A plain img: a data URL SVG needs no optimisation, so next/image would add nothing here. */}
      <img src={url(sketchSvg(400, 300, route, restaurant, home, r, riderInitials, delivered))} alt={label}
           width={400} height={300} decoding="sync" className="absolute inset-0 size-full object-cover" />
    </picture>
  )
}

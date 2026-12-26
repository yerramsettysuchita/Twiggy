"use client"
/**
 * Delivery map: OpenStreetMap tiles through Leaflet (attribution shown, as OSM's licence asks), the route the
 * backend sends (a road route precomputed once from OSRM, or a straight line labelled as approximate), the
 * restaurant, home and the fictional rider. Leaflet touches `window`, so it loads in an effect, never on the server.
 * No live routing or geocoding call happens here: every coordinate comes from our own API.
 *
 * Styling (presentation only): the tiles are softened with a CSS filter (.track-map in globals.css) so the route
 * reads first; the part already ridden is drawn solid in the accent, the rest solid muted grey, split at the rider's
 * `progress` (0 restaurant, 1 door) from the API. Between two server updates (every 2 s) the rider glides from
 * the old point to the new one; with reduced motion it jumps.
 *
 * Loading: the page first shows a route sketch (route-sketch.tsx) drawn from the same order data. This map sits on
 * top of it, invisible, and fades in only when the tile layer fires `load` (every tile in view has finished) and
 * at least one tile really arrived, then calls onReady. Until then nothing half-drawn is shown; if the tiles never arrive, the sketch stays.
 */
import { useEffect, useRef, useState } from "react"
import "leaflet/dist/leaflet.css"
import type * as L from "leaflet"
import { ACCENT, AHEAD, INK, riderSvg, split } from "@/components/twiggy/route-sketch"

type Point = { lat: number; lng: number }

/** A round pin with its name under it ("Restaurant", "Home"), so the two ends read without a legend. */
const pinHtml = (bg: string, fg: string, svg: string, ring: string, label: string) =>
  `<span style="position:relative;display:grid;place-items:center;width:36px;height:36px;border-radius:9999px;background:${bg};color:${fg};` +
  `border:3px solid ${ring};box-shadow:0 2px 8px rgba(0,0,0,.25)">${svg}` +
  `<span style="position:absolute;top:40px;left:50%;transform:translateX(-50%);white-space:nowrap;padding:2px 8px;` +
  `border-radius:9999px;background:#fff;color:${INK};font:600 12px/16px -apple-system,system-ui,sans-serif;` +
  `box-shadow:0 1px 4px rgba(0,0,0,.18)">${label}</span></span>`
const STORE = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 10v10h16V10M3 10l2-6h14l2 6M9 20v-6h6v6"/></svg>`
const HOME = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 11l9-7 9 7M5 10v10h14V10"/></svg>`

export function TrackMap({ route, restaurant, home, rider, riderInitials, delivered = false, onReady }: {
  route: number[][]
  restaurant: Point
  home: Point
  rider?: (Point & { progress?: number }) | null
  riderInitials?: string
  delivered?: boolean
  onReady?: () => void
}) {
  const box = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map | null>(null)
  const riderMark = useRef<L.Marker | null>(null)
  const ridden = useRef<L.Polyline | null>(null)
  const ahead = useRef<L.Polyline | null>(null)
  const lib = useRef<typeof L | null>(null)
  const line = useRef<number[][]>([])
  const glide = useRef<number | null>(null)
  const [shown, setShown] = useState(false)

  // build the map once
  useEffect(() => {
    let cancelled = false
    void import("leaflet").then((leaflet) => {
      if (cancelled || !box.current || map.current) return
      lib.current = leaflet
      // no +/- buttons on the route (they read as crosses on a small card); pinch and double tap still zoom
      const m = leaflet.map(box.current, { zoomControl: false, attributionControl: true, scrollWheelZoom: false })
      const tiles = leaflet.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        detectRetina: true, // sharper tiles on 2x and 3x phone screens (the same OSM tiles, one zoom level up)
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      })
      // Leaflet fires "load" when every tile in view has finished, failed ones included: reveal the map only if at
      // least one tile really arrived, so an unreachable tile server leaves the sketch in place, not a grey box
      let arrived = 0
      tiles.on("tileload", () => { arrived++ })
      tiles.on("load", () => {
        if (cancelled || !arrived) return
        tiles.off("load")
        setShown(true)
        onReady?.()
      })
      tiles.addTo(m)
      line.current = route.length >= 2 ? route : [[restaurant.lat, restaurant.lng], [home.lat, home.lng]]
      // a white casing under both parts keeps the route legible on any tile
      const casing = leaflet.polyline(line.current as L.LatLngExpression[], { color: "#fff", weight: 9, opacity: 0.9 }).addTo(m)
      ahead.current = leaflet.polyline(line.current as L.LatLngExpression[], { color: AHEAD, weight: 5, lineCap: "round", lineJoin: "round" }).addTo(m)
      ridden.current = leaflet.polyline([], { color: ACCENT, weight: 6, lineCap: "round", lineJoin: "round" }).addTo(m)
      const pin = (html: string) => leaflet.divIcon({ className: "", iconSize: [36, 36], iconAnchor: [18, 18], html })
      leaflet.marker([restaurant.lat, restaurant.lng], { icon: pin(pinHtml("#fff", INK, STORE, INK, "Restaurant")), title: "Restaurant",
                                                          alt: "Restaurant", keyboard: false }).addTo(m)
      leaflet.marker([home.lat, home.lng], { icon: pin(pinHtml(INK, "#fff", HOME, "#fff", "Home")), title: "Your address",
                                              alt: "Your address", keyboard: false }).addTo(m)
      m.fitBounds(casing.getBounds(), { padding: [44, 44] })
      // the card may still be settling its size on first paint: measure again, then frame the route
      requestAnimationFrame(() => {
        if (cancelled) return
        m.invalidateSize()
        m.fitBounds(casing.getBounds(), { padding: [44, 44], maxZoom: 16 })
      })
      map.current = m
      paint(rider ?? null)
    })
    return () => {
      cancelled = true
      if (glide.current) cancelAnimationFrame(glide.current)
      map.current?.remove()
      map.current = null
      riderMark.current = null
    }
    // the route and the two ends never change for an order
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  /** Draw the ridden / ahead split and place the rider (gliding from where it was). */
  function paint(next: (Point & { progress?: number }) | null) {
    const leaflet = lib.current
    const m = map.current
    if (!leaflet || !m) return
    const progress = next?.progress ?? (delivered ? 1 : 0)
    const [done, rest] = split(line.current, progress)
    ridden.current?.setLatLngs(done as L.LatLngExpression[])
    ahead.current?.setLatLngs(rest as L.LatLngExpression[])
    if (!next) {
      riderMark.current?.remove()
      riderMark.current = null
      return
    }
    if (!riderMark.current) {
      const icon = leaflet.divIcon({
        className: "", iconSize: [44, 44], iconAnchor: [22, 22],
        html: `<span style="position:relative;display:grid;place-items:center;width:44px;height:44px">` +
          `<span class="rider-halo" style="position:absolute;inset:0;border-radius:9999px;background:${ACCENT}"></span>` +
          `<span style="position:relative;display:grid;place-items:center;width:38px;height:38px;border-radius:9999px;background:${ACCENT};` +
          `border:3px solid #fff;box-shadow:0 2px 10px rgba(0,0,0,.35)">${riderSvg(20)}</span></span>`,
      })
      riderMark.current = leaflet.marker([next.lat, next.lng], { icon, title: riderInitials ? `Rider ${riderInitials}` : "Rider", alt: "Rider", keyboard: false,
                                                                 zIndexOffset: 1000 }).addTo(m)
      return
    }
    const mark = riderMark.current
    const from = mark.getLatLng()
    if (glide.current) cancelAnimationFrame(glide.current)
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return void mark.setLatLng([next.lat, next.lng])
    const start = performance.now()
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / 1800)
      const e = 1 - Math.pow(1 - t, 3)
      mark.setLatLng([from.lat + (next.lat - from.lat) * e, from.lng + (next.lng - from.lng) * e])
      glide.current = t < 1 ? requestAnimationFrame(step) : null
    }
    glide.current = requestAnimationFrame(step)
  }

  // move the rider as updates stream in
  useEffect(() => {
    paint(rider ?? null)
    // paint reads refs only; it changes when the rider or the delivered flag does
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rider?.lat, rider?.lng, rider?.progress, riderInitials, delivered])

  // The fade lives on a wrapper: Leaflet adds its own classes to the box it is given, and React would wipe them if
  // that box's className changed between renders, so the box keeps one constant className.
  return (
    <div aria-hidden={shown ? undefined : true}
         className={`absolute inset-0 transition-opacity duration-500 motion-reduce:transition-none ${shown ? "opacity-100" : "invisible opacity-0"}`}>
      <div ref={box} role="img" aria-label="Map of the delivery route from the restaurant to your address"
           className="track-map size-full overflow-hidden" />
    </div>
  )
}

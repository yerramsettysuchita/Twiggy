"use client"
/**
 * The delivery pin: OpenStreetMap tiles through Leaflet (attribution shown, as OSM's licence asks) and one draggable
 * pin. Drag the pin or tap the map to move it; the parent then asks our backend what is there (never Nominatim from
 * the browser). Leaflet touches `window`, so it loads in an effect, never on the server.
 * The typed address fields beside the map are the keyboard and screen reader path; the map is a pointer aid.
 */
import { useEffect, useRef } from "react"
import "leaflet/dist/leaflet.css"
import type * as L from "leaflet"
import { ACCENT } from "@/components/twiggy/route-sketch"

export type Point = { lat: number; lng: number }

const PIN = `<span style="display:block;width:34px;height:44px;transform:translateY(-6px)"><svg width="34" height="44" viewBox="0 0 34 44" aria-hidden="true">` +
  `<path d="M17 43C17 43 32 27.5 32 16.5A15 15 0 1 0 2 16.5C2 27.5 17 43 17 43Z" fill="${ACCENT}" stroke="#fff" stroke-width="3"/>` +
  `<circle cx="17" cy="16.5" r="5.5" fill="#fff"/></svg></span>`

export function PinMap({ point, onMove, className }: { point: Point; onMove: (p: Point) => void; className?: string }) {
  const box = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map | null>(null)
  const pin = useRef<L.Marker | null>(null)
  const moved = useRef(onMove)
  useEffect(() => { moved.current = onMove }, [onMove])

  useEffect(() => { // build the map once
    let cancelled = false
    void import("leaflet").then((leaflet) => {
      if (cancelled || !box.current || map.current) return
      const m = leaflet.map(box.current, { zoomControl: true, attributionControl: true, scrollWheelZoom: false })
        .setView([point.lat, point.lng], 17)
      leaflet.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19, detectRetina: true,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      }).addTo(m)
      const icon = leaflet.divIcon({ className: "", iconSize: [34, 44], iconAnchor: [17, 44], html: PIN })
      const p = leaflet.marker([point.lat, point.lng], { icon, draggable: true, title: "Delivery pin", alt: "Delivery pin", keyboard: false })
        .addTo(m)
      p.on("dragend", () => { const ll = p.getLatLng(); moved.current({ lat: ll.lat, lng: ll.lng }) })
      m.on("click", (e: L.LeafletMouseEvent) => { p.setLatLng(e.latlng); moved.current({ lat: e.latlng.lat, lng: e.latlng.lng }) })
      map.current = m
      pin.current = p
    })
    return () => {
      cancelled = true
      map.current?.remove()
      map.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- built once; later points arrive through the effect below
  }, [])

  useEffect(() => { // a point from outside (search result, the location fix, a city chosen): move pin and view
    const p = pin.current
    if (!p) return
    const at = p.getLatLng()
    if (Math.abs(at.lat - point.lat) < 1e-7 && Math.abs(at.lng - point.lng) < 1e-7) return
    p.setLatLng([point.lat, point.lng])
    map.current?.setView([point.lat, point.lng], Math.max(map.current.getZoom(), 16))
  }, [point.lat, point.lng])

  return (
    <div className={className}>
      <div ref={box} role="region" aria-label="Map. Drag the pin, or tap the map, to mark your door. The address fields below can be typed instead."
           className="pin-map h-full w-full overflow-hidden rounded-[20px] bg-surface" />
    </div>
  )
}

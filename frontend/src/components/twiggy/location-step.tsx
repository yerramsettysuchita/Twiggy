"use client"
/**
 * /location: the exact delivery address. The first time inside the account it is a step of the entry (stage
 * "locate"); later the header and the profile open it to add (?mode=add) or edit (?edit=<id>) a saved address.
 *
 * 1. A short explanation first, then the browser's location permission only if the person taps "Use my current
 *    location" (the Permissions-Policy allows geolocation for this site only).
 * 2. With a fix, the point goes on a Leaflet map with a draggable pin, and our backend says what is there
 *    (GET /api/geo/reverse: Nominatim with our user agent, cached, 1 request per second; or the offline list of
 *    known places), which prefills the street, area and pincode. The attribution it returns is shown.
 * 3. Denied, unavailable or slow: search for the address (GET /api/geo/search) or pick the spot on the map.
 *    Never blocked.
 * 4. Outside the 6 cities or the delivery radius: said plainly, with the cities Twiggy serves to pick from.
 * 5. The person types flat, building, street, landmark, pincode and a label; POST /api/me/addresses saves it with the
 *    pin's point. The server checks the service area again: the browser's answer is never trusted alone.
 */
import { useCallback, useEffect, useRef, useState } from "react"
import { useRouter, useSearchParams } from "next/navigation"
import { Crosshair, Map as MapIcon, MapPin, Search } from "lucide-react"
import dynamic from "next/dynamic"
import { Button } from "@/components/ds/button"
import { Chip } from "@/components/ds/chip"
import { Field, FormNote, TextInput } from "@/components/ds/field"
import { api, CITIES, errorOf, type Schemas } from "@/lib/api/client"
import { nextFrom } from "@/lib/access"
import { useCart } from "@/lib/cart"
import { firstName, useSession } from "@/lib/session"
import { EntryLayout, EntryTitle } from "./entry-layout"
import type { Point } from "./pin-map"

const PinMap = dynamic(() => import("./pin-map").then((m) => m.PinMap), {
  ssr: false, loading: () => <div className="h-full w-full rounded-[20px] bg-surface" aria-hidden />,
})

type GeoResult = Schemas["GeoResult"]
type GeoPlace = Schemas["GeoPlace"]
type Label = "home" | "work" | "other"
const CENTRES: Record<string, Point> = {
  Bengaluru: { lat: 12.9716, lng: 77.5946 }, Mumbai: { lat: 19.076, lng: 72.8777 }, Delhi: { lat: 28.6139, lng: 77.209 },
  Hyderabad: { lat: 17.385, lng: 78.4867 }, Chennai: { lat: 13.0827, lng: 80.2707 }, Pune: { lat: 18.5204, lng: 73.8567 },
}
const WHY = "We use your location only to show delivery times and send the rider to the right place."

export function LocationStep() {
  const { profile, stage, refresh } = useSession()
  const { refresh: refreshCart } = useCart()
  const router = useRouter()
  const params = useSearchParams()
  const editId = Number(params.get("edit")) || null
  const first = stage === "locate"
  const [phase, setPhase] = useState<"ask" | "pin">("ask")
  const [point, setPoint] = useState<Point | null>(null)
  const [source, setSource] = useState<"gps" | "search" | "map">("map")
  const [geo, setGeo] = useState<GeoResult | null>(null)
  const [place, setPlace] = useState<GeoPlace | null>(null)
  const [locating, setLocating] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [query, setQuery] = useState("")
  const [results, setResults] = useState<GeoResult | null>(null)
  const [searching, setSearching] = useState(false)
  const [form, setForm] = useState({ flat: "", building: "", street: "", landmark: "", pincode: "" })
  const [label, setLabel] = useState<Label>("home")
  const [makeDefault, setMakeDefault] = useState(true)
  const touched = useRef<Set<string>>(new Set())
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // editing a saved address: its words and its point
  useEffect(() => {
    const a = editId ? profile?.addresses?.find((x) => x.id === editId) : null
    if (!a) return
    // eslint-disable-next-line react-hooks/set-state-in-effect -- load the address being edited once it is known
    setForm({ flat: a.flat, building: a.building, street: a.street, landmark: a.landmark, pincode: a.pincode })
    setLabel(a.label)
    setMakeDefault(a.is_default)
    touched.current = new Set(["flat", "building", "street", "landmark", "pincode"])
    setPoint({ lat: a.lat, lng: a.lng })
    setSource(a.source as "gps" | "search" | "map")
    setPhase("pin")
  }, [editId, profile?.addresses])

  /** What is at this point (our backend), prefilling only the fields the person has not typed in. */
  const lookUp = useCallback(async (p: Point) => {
    const { data } = await api.GET("/api/geo/reverse", { params: { query: { lat: p.lat, lng: p.lng } } })
    if (!data) return
    setGeo(data)
    const found = data.places[0] ?? null
    setPlace(found)
    if (!found) return
    setForm((f) => ({
      ...f,
      street: touched.current.has("street") ? f.street : [found.street, found.area].filter(Boolean).join(", "),
      pincode: touched.current.has("pincode") ? f.pincode : found.pincode,
    }))
  }, [])

  const goTo = useCallback((p: Point, how: "gps" | "search" | "map") => {
    setPoint(p)
    setSource(how)
    setPhase("pin")
    void lookUp(p)
  }, [lookUp])

  function locateMe() {
    setNotice(null)
    if (!("geolocation" in navigator)) {
      setNotice("This browser cannot share a location. Search for your address or pick it on the map.")
      return
    }
    setLocating(true)
    navigator.geolocation.getCurrentPosition(
      (pos) => { setLocating(false); goTo({ lat: pos.coords.latitude, lng: pos.coords.longitude }, "gps") },
      (err) => {
        setLocating(false)
        setNotice(err.code === err.PERMISSION_DENIED
          ? "Location is off for Twiggy, and that is fine. Search for your address or pick it on the map."
          : "We could not get your location just now. Search for your address or pick it on the map.")
      },
      { enableHighAccuracy: true, timeout: 12_000, maximumAge: 60_000 },
    )
  }

  async function search(e: React.FormEvent) {
    e.preventDefault()
    if (query.trim().length < 2) return
    setSearching(true)
    const { data, error } = await api.GET("/api/geo/search", { params: { query: { q: query.trim(), city: profile?.city } } })
    setSearching(false)
    if (!data) return setNotice(errorOf(error).message)
    setResults(data)
  }

  const pickCity = (c: string) => goTo(CENTRES[c], "map")
  /** One handler for every address field (by its name): a field the person typed in is never prefilled again. */
  function onField(e: React.ChangeEvent<HTMLInputElement>) {
    const k = e.target.name as keyof typeof form
    const v = k === "pincode" ? e.target.value.replace(/\D/g, "").slice(0, 6) : e.target.value
    touched.current.add(k)
    setForm((f) => ({ ...f, [k]: v }))
  }

  async function save(e: React.FormEvent) {
    e.preventDefault()
    if (!point || !place?.city) return
    setSaving(true)
    setError(null)
    const body = { ...form, label, city: place.city, lat: point.lat, lng: point.lng, source, make_default: first || makeDefault }
    const { data, error } = editId
      ? await api.PUT("/api/me/addresses/{address_id}", { params: { path: { address_id: editId } }, body })
      : await api.POST("/api/me/addresses", { body })
    if (!data) {
      setSaving(false)
      return setError(errorOf(error).message)
    }
    await refresh() // the profile now holds the address (and, if default, its point): ETAs and fees follow
    void refreshCart()
    router.replace(nextFrom(params) === "/" && !first ? "/profile" : nextFrom(params))
  }

  const outside = place && !place.inside
  const canSave = !!point && !!place?.inside && form.flat.trim() && form.street.trim().length >= 2 && /^[1-9]\d{5}$/.test(form.pincode)
  const name = firstName(profile)

  if (!profile) return <main className="min-h-dvh bg-white" aria-busy="true" aria-label="Loading" />
  return (
    <EntryLayout>
      {phase === "ask" ? (
        <>
          <EntryTitle title={first ? `${name ? `${name}, where` : "Where"} should we deliver?` : editId ? "Edit address" : "Add an address"}
                      lead={WHY} />
          <div className="space-y-2">
            <Button size="lg" block loading={locating} onClick={locateMe}><Crosshair aria-hidden />Use my current location</Button>
            <Button size="lg" block variant="secondary" onClick={() => pickCity(profile.city)}><MapIcon aria-hidden />Pick on the map</Button>
          </div>
          {notice && <FormNote tone="note" className="mt-fib2">{notice}</FormNote>}
          <AddressSearch query={query} setQuery={setQuery} onSubmit={search} searching={searching} results={results}
                         onPick={(p) => goTo({ lat: p.lat, lng: p.lng }, "search")} />
        </>
      ) : point && (
        <form onSubmit={save} noValidate>
          <EntryTitle title={editId ? "Edit address" : "Confirm your address"}
                      lead="Drag the pin to your door. The rider follows the pin; the lines below help them find you." />
          <PinMap point={point} onMove={(p) => { setPoint(p); setSource(source === "gps" ? "gps" : "map"); void lookUp(p) }}
                  className="h-64 sm:h-72" />
          {geo && (
            <p className="mt-2 type-caption text-ink-2">
              {place?.label && <span className="font-semibold text-ink">{place.label}. </span>}
              {geo.note} <span className="break-words">{geo.attribution}</span>
            </p>
          )}

          {outside ? (
            <OutsideArea place={place} radius={geo?.radius_km ?? 12.5} onCity={pickCity} />
          ) : (
            <div className="mt-fib3 space-y-fib2">
              {place?.city && (
                <p className="flex items-center gap-2 type-subhead">
                  <MapPin className="size-4 text-accent-600" aria-hidden />Delivering in <strong className="font-semibold">{place.city}</strong>
                  {place.city !== profile.city && <span className="text-ink-2">(your restaurants will be from {place.city})</span>}
                </p>
              )}
              <div className="grid gap-fib2 sm:grid-cols-2">
                <Field id="flat" label="Flat / house no."><TextInput id="flat" name="flat" value={form.flat} onChange={onField} autoComplete="address-line1" required /></Field>
                <Field id="building" label="Building (optional)"><TextInput id="building" name="building" value={form.building} onChange={onField} /></Field>
              </div>
              <Field id="street" label="Street and area"><TextInput id="street" name="street" value={form.street} onChange={onField} autoComplete="address-line2" required /></Field>
              <div className="grid gap-fib2 sm:grid-cols-[1fr_10rem]">
                <Field id="landmark" label="Landmark (optional)"><TextInput id="landmark" name="landmark" value={form.landmark} onChange={onField} /></Field>
                <Field id="pincode" label="Pincode"><TextInput id="pincode" inputMode="numeric" name="pincode" value={form.pincode} onChange={onField} autoComplete="postal-code" className="num" required /></Field>
              </div>
              <fieldset>
                <legend className="mb-2 type-subhead font-semibold">Save as</legend>
                <div className="flex flex-wrap gap-2">
                  {(["home", "work", "other"] as const).map((l) => (
                    <Chip key={l} selected={label === l} onClick={() => setLabel(l)}>{l === "home" ? "Home" : l === "work" ? "Work" : "Other"}</Chip>
                  ))}
                </div>
              </fieldset>
              {!first && (
                <label className="flex items-center gap-2 type-subhead">
                  <input type="checkbox" checked={makeDefault} onChange={(e) => setMakeDefault(e.target.checked)} className="size-5 accent-accent-600" />
                  Deliver here from now on
                </label>
              )}
              {error && <FormNote tone="error">{error}</FormNote>}
              {/* the form is long (map, then the address lines): Save stays in reach at the bottom of the screen */}
              <div className="sticky bottom-0 z-10 -mx-1 bg-paper px-1 pb-4 pt-3 shadow-[0_-13px_13px_-8px_var(--color-paper)] lg:-mx-fib4 lg:bg-white lg:px-fib4 lg:pb-3 lg:shadow-[0_-13px_13px_-8px_#fff]">
                <Button type="submit" size="lg" block loading={saving} disabled={!canSave}>Save address</Button>
              </div>
            </div>
          )}
          {!editId && (
            <Button type="button" variant="ghost" block className="mt-2" onClick={() => { setPhase("ask"); setPlace(null); setGeo(null) }}>
              Search again
            </Button>
          )}
        </form>
      )}
    </EntryLayout>
  )
}

function AddressSearch({ query, setQuery, onSubmit, searching, results, onPick }: {
  query: string; setQuery: (q: string) => void; onSubmit: (e: React.FormEvent) => void; searching: boolean
  results: GeoResult | null; onPick: (p: GeoPlace) => void
}) {
  return (
    <div className="mt-fib3 border-t border-hairline pt-fib3">
      <form onSubmit={onSubmit} role="search" className="flex gap-2">
        <label htmlFor="addr-q" className="sr-only">Search for your address</label>
        <TextInput id="addr-q" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search for an area, street or place" />
        <Button type="submit" variant="secondary" loading={searching} aria-label="Search"><Search aria-hidden /></Button>
      </form>
      {results && (
        <div className="mt-fib2" aria-live="polite">
          {results.places.length ? (
            <ul className="divide-y divide-hairline overflow-hidden rounded-[16px] bg-surface">
              {results.places.map((p) => (
                <li key={`${p.lat},${p.lng}`}>
                  <button type="button" onClick={() => onPick(p)} className="flex w-full items-start gap-2 px-fib2 py-3 text-left hover:bg-surface-2">
                    <MapPin className="mt-0.5 size-4 shrink-0 text-accent-600" aria-hidden />
                    <span className="min-w-0">
                      <span className="block type-subhead font-semibold">{p.label}</span>
                      <span className="block type-caption text-ink-2">
                        {[p.area, p.place_city].filter(Boolean).join(", ")}{p.inside ? "" : " · outside our delivery area"}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          ) : <p className="type-subhead text-ink-2">No match. Try an area name, or pick the spot on the map.</p>}
          <p className="mt-2 type-caption text-ink-2">{results.note} {results.attribution}</p>
        </div>
      )}
    </div>
  )
}

/** Outside the 6 cities or the radius: an honest no, and the cities Twiggy serves to choose from. */
function OutsideArea({ place, radius, onCity }: { place: GeoPlace; radius: number; onCity: (c: string) => void }) {
  return (
    <section aria-labelledby="outside-title" className="mt-fib3 rounded-[20px] bg-warning-tint p-fib3" role="status">
      <h2 id="outside-title" className="type-headline">We don&rsquo;t deliver here yet</h2>
      <p className="mt-1 type-subhead text-ink">
        {place.place_city && place.place_city !== place.nearest_city ? `${place.place_city} is` : "This spot is"} {Math.round(place.km_from_centre)} km from the nearest city we serve ({place.nearest_city}).
        Twiggy delivers within {radius} km of the centre of {CITIES.join(", ")}.
      </p>
      <p className="mt-fib2 type-subhead font-semibold">Pick a city to place your pin there:</p>
      <div className="mt-2 flex flex-wrap gap-2">
        {CITIES.map((c) => <Chip key={c} onClick={() => onCity(c)}>{c}</Chip>)}
      </div>
    </section>
  )
}

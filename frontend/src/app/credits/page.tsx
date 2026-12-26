/**
 * /credits: who made what the app shows. Public (no onboarding), linked from every storefront footer.
 * The illustrations are owner-generated art; the list comes from the same art-manifest.json the pages read, so it
 * names exactly the pictures that ship. Photo credits come from photos.json (generated with the photos).
 */
import type { Metadata } from "next"
import Link from "next/link"
import { Wordmark } from "@/components/brand/logo"
import art from "@/lib/art-manifest.json"
import photos from "@/lib/photos.json"
import { cn, PAGE } from "@/lib/utils"

export const metadata: Metadata = { title: "Credits", description: "Illustrations, photos, map data, fonts and open-source software used by Twiggy." }

const ART_NAMES: Record<string, string> = { "hero-thali": "the thali on the home page", "eating-scene": "the meal scene on the first page" }
const artNames = Object.keys(art.art).map((n) => ART_NAMES[n] ?? (n.startsWith("icon-") ? `the ${n.slice(5).replaceAll("-", " ")} icon` : `the ${n.slice(5).replaceAll("-", " ")} picture`))

const photographers = (() => {
  const groups = photos.groups as unknown as Record<string, [string, string][]>
  const all = Object.values(groups).flatMap((g) => g.filter(([src, c]) => src && c).map(([, c]) => c))
  return [...new Set(all)].sort((a, b) => a.localeCompare(b, "en", { sensitivity: "base" }))
})()

export default function CreditsPage() {
  const link = "font-medium text-accent-700 underline underline-offset-4"
  return (
    <div className={cn(PAGE, "max-w-3xl py-fib4")}>
      <Link href="/" aria-label="Twiggy home" className="inline-block rounded-md"><Wordmark className="h-7 w-auto" title="Twiggy" /></Link>
      <h1 className="mt-fib4 type-title">Credits</h1>
      <p className="mt-2 type-body text-ink-2">Twiggy is built from free, openly licensed work. Thank you to everyone below.</p>

      <section aria-labelledby="c-art" className="mt-fib4 space-y-2">
        <h2 id="c-art" className="type-section">Illustrations</h2>
        <p className="type-body">
          The illustrations are owner-generated art, made for Twiggy with an AI image tool in one shared &ldquo;Indian indie
          comic&rdquo; style.{artNames.length ? ` In use now: ${artNames.join(", ")}.` : ""} Where a picture is not ready yet,
          an original drawing made for Twiggy in code is shown instead. The borders, the kolam dividers and the ink strokes
          are original drawings too.
        </p>
      </section>

      <section aria-labelledby="c-photos" className="mt-fib4 space-y-2">
        <h2 id="c-photos" className="type-section">Food photos</h2>
        <p className="type-body">
          From <a href="https://pixabay.com/service/license-summary/" className={link}>Pixabay</a> (Pixabay Content License) and{" "}
          <a href="https://unsplash.com/license" className={link}>Unsplash</a> (Unsplash License), each reviewed by eye for the dish it shows.
          Photographers ({photographers.length}):
        </p>
        <ul className="columns-1 gap-fib3 type-subhead text-ink-2 sm:columns-2">
          {photographers.map((p) => <li key={p} className="break-inside-avoid py-0.5">{p}</li>)}
        </ul>
      </section>

      <section aria-labelledby="c-other" className="mt-fib4 space-y-2">
        <h2 id="c-other" className="type-section">Maps, fonts and software</h2>
        <ul className="list-disc space-y-1 pl-5 type-body">
          <li>Map data &copy; <a href="https://www.openstreetmap.org/copyright" className={link}>OpenStreetMap contributors</a> (ODbL), drawn with Leaflet (BSD-2-Clause).</li>
          <li>Restaurant area names (for example &ldquo;Jogappa Layout&rdquo;): the dataset coordinates named once by OpenStreetMap Nominatim reverse geocoding, &copy; <a href="https://www.openstreetmap.org/copyright" className={link}>OpenStreetMap contributors</a> (ODbL). Live weather, when switched on: <a href="https://open-meteo.com/" className={link}>Open-Meteo</a> (CC BY 4.0).</li>
          <li>Inter by Rasmus Andersson, SIL Open Font License 1.1.</li>
          <li>Next.js and React (MIT), Base UI (MIT), Tailwind CSS (MIT).</li>
          <li>Icons: <a href="https://lucide.dev/license" className={link}>Lucide</a> (ISC licence), drawn with a slightly heavier ink pen for Twiggy.</li>
          <li>The logo is original work for Twiggy. The full list with versions is in CREDITS.md in the repository.</li>
        </ul>
      </section>
    </div>
  )
}

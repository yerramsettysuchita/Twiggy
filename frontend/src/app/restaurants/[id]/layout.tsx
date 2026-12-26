import type { Metadata } from "next"
import data from "@/lib/og-restaurants.json"

type Og = { name: string; cuisine: string; city: string }
const RESTAURANTS = data as Record<string, Og>

/** The 120 restaurant ids are known at build time, so titles and share cards are prerendered. */
export function generateStaticParams() {
  return Object.keys(RESTAURANTS).map((id) => ({ id }))
}

/** Page title and share text for a restaurant (the menu itself loads in the client page, per user). */
export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  const { id } = await params
  const r = RESTAURANTS[id]
  if (!r) return { title: "Restaurant" }
  const description = `${r.cuisine} in ${r.city}. Every dish checked against your diet and allergies, with an honest bill.`
  return { title: r.name, description, openGraph: { title: `${r.name} on Twiggy`, description } }
}

export default function RestaurantLayout({ children }: { children: React.ReactNode }) {
  return children
}

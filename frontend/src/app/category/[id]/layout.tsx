import type { Metadata } from "next"
import data from "@/lib/category-photos.json"

const LABELS = Object.fromEntries(data.categories.map((c) => [c.id, c.label])) as Record<string, string>

/** The category ids are known at build time (they mirror backend/app/services/categories.py), so titles prerender. */
export function generateStaticParams() {
  return data.categories.map((c) => ({ id: c.id }))
}

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  const { id } = await params
  const label = LABELS[id]
  return label ? { title: label, description: `${label} near you, only dishes that fit your diet and allergies.` } : { title: "Category" }
}

export default function CategoryLayout({ children }: { children: React.ReactNode }) {
  return children
}

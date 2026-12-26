import type { Metadata } from "next"
import { LocationStep } from "@/components/twiggy/location-step"

export const metadata: Metadata = { title: "Delivery address" }

export default function LocationPage() {
  return <LocationStep />
}

import type { Metadata } from "next"
import { PassportChoice } from "@/components/twiggy/passport-choice"

export const metadata: Metadata = { title: "Choose your passport" }

export default function PassportPage() {
  return <PassportChoice />
}

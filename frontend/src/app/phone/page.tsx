import type { Metadata } from "next"
import { PhoneStep } from "@/components/twiggy/phone-step"

export const metadata: Metadata = { title: "Your mobile number" }

export default function PhonePage() {
  return <PhoneStep />
}

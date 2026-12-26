import type { Metadata } from "next"
import { VerifyForm } from "@/components/twiggy/verify-form"

export const metadata: Metadata = { title: "Verify your email" }

export default function VerifyPage() {
  return <VerifyForm />
}

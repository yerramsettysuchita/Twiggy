import type { Metadata } from "next"
import { OnboardingStep } from "@/components/twiggy/onboarding"

export const metadata: Metadata = { title: "Set up your food profile" }

export default function OnboardingPage() {
  return <OnboardingStep />
}

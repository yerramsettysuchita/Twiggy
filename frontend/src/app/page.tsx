/**
 * "/": the first page. Signed out it is the 3 onboarding questions (diet, allergies, city), prerendered so they are
 * the first paint; signed in and ready it is Home (components/twiggy/root-switch.tsx). AppShell sends a half-finished
 * account on to its next step.
 */
import { Onboarding } from "@/components/twiggy/onboarding"
import { RootSwitch } from "@/components/twiggy/root-switch"

export default function Page() {
  return <RootSwitch first={<Onboarding />} />
}

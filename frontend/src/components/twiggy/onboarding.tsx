"use client"
/**
 * The 3 onboarding questions: diet, allergens and city, before any menu, so every dish is checked from the first
 * screen. Two places use it:
 *   - "/" while signed out (the first page): the answers are held in this browser (lib/passport.ts) and the
 *     visitor continues to sign up or log in; the new account is created with them, an existing one is asked
 *     before they replace its saved passport.
 *   - /onboarding for a signed-in account that has no passport yet (it signed up elsewhere without answers): saved
 *     at once with PATCH /api/me (onboarded: true). Until then the server refuses its menus, carts and orders.
 *
 * Three steps in one form, laid out as a swipeable scroll-snap carousel: one step is in view, the others sit
 * beside it. Nothing is hidden or inert, so keyboard focus (and a test that clicks "Peanut" straight after
 * "Vegetarian") simply scrolls the right step into view. The progress bar follows the scroll position.
 */
import { useEffect, useRef, useState } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { ArrowLeft, ArrowRight, Check, Loader2, MapPin, ShieldCheck } from "lucide-react"
import { nextFrom, withNext } from "@/lib/access"
import { ALLERGENS, CITIES, DIETS } from "@/lib/api/client"
import { useSession } from "@/lib/session"
import { cn } from "@/lib/utils"
import { AllergyArt, CityArt, DietArt } from "./onboarding-art"
import { EntryLayout, entryLink } from "./entry-layout"

const DIET_NOTE: Record<string, string> = {
  veg: "No meat, fish or egg",
  eggetarian: "Vegetarian, plus egg",
  jain: "Jain-friendly dishes only",
  nonveg: "Everything on the menu",
}
const STEPS = ["Diet", "Allergies", "City"] as const

export function Onboarding({ signedIn = false }: { signedIn?: boolean }) {
  const { profile, update, logout, answers, setAnswers } = useSession()
  const router = useRouter()
  const [diet, setDiet] = useState<"veg" | "eggetarian" | "jain" | "nonveg">(answers?.diet ?? "veg")
  const [allergens, setAllergens] = useState<string[]>(answers?.allergens ?? [])
  const [city, setCity] = useState<string>(answers?.city ?? "Bengaluru")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [step, setStep] = useState(0)
  const track = useRef<HTMLDivElement>(null)
  const panels = useRef<(HTMLFieldSetElement | null)[]>([])

  useEffect(() => { // the progress follows the carousel, however it moved (buttons, swipe, keyboard focus)
    const el = track.current
    if (!el) return
    const on = () => setStep(Math.max(0, Math.min(2, Math.round(el.scrollLeft / Math.max(1, el.clientWidth)))))
    el.addEventListener("scroll", on, { passive: true })
    return () => el.removeEventListener("scroll", on)
  }, [])

  const go = (i: number) => {
    const el = track.current
    if (!el) return
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    el.scrollTo({ left: i * el.clientWidth, behavior: reduce ? "auto" : "smooth" })
    window.setTimeout(() => panels.current[i]?.focus({ preventScroll: true }), reduce ? 0 : 450)
  }
  const toggle = (a: string) => setAllergens((xs) => (xs.includes(a) ? xs.filter((x) => x !== a) : [...xs, a]))

  // answers held from an earlier visit (they arrive after the first render, from localStorage)
  useEffect(() => {
    if (!answers) return
    // eslint-disable-next-line react-hooks/set-state-in-effect -- start from the answers already given
    setDiet(answers.diet); setAllergens(answers.allergens); setCity(answers.city)
  }, [answers])

  async function start(e: React.FormEvent) {
    e.preventDefault()
    setError(null)
    if (!signedIn) { // no account yet: hold the answers, then sign up or log in
      setAnswers({ diet, allergens, city })
      // read here, not with useSearchParams: "/" stays a static page whose first paint is this form
      router.push(withNext("/signup", nextFrom(new URLSearchParams(window.location.search))))
      return
    }
    setBusy(true)
    const err = await update({ diet, allergens, city, onboarded: true })
    setBusy(false)
    if (err) return setError(err)
    // AppShell now sees the account's next step (its delivery address) and continues
  }

  const pill = (on: boolean) => cn(
    "inline-flex h-11 items-center gap-1.5 rounded-full px-4 text-[15px] font-medium transition duration-(--duration-fast)",
    on ? "bg-accent-600 text-white shadow-button" : "bg-surface text-ink hover:bg-surface-2",
  )
  const next = "inline-flex h-12 items-center justify-center gap-2 rounded-full bg-accent-600 px-6 text-[17px] font-semibold text-white shadow-button transition hover:bg-accent-700 disabled:opacity-60"
  const back = "inline-flex h-12 items-center justify-center gap-1.5 rounded-full px-4 text-[15px] font-medium text-ink-2 transition hover:bg-surface hover:text-ink"
  const panel = "onb-panel w-full min-w-0 shrink-0 snap-center snap-always space-y-fib3 px-1 pb-2 outline-none"

  return (
    <EntryLayout
      below={signedIn
        ? <>Signed in as {profile?.email}. <button type="button" onClick={() => void logout()} className={entryLink}>Not you? Log out</button></>
        : <>Already have an account? <Link href="/login" className={entryLink}>Log in</Link></>}>
          <h1 className="sr-only">Set up your Food Safety Passport</h1>
          {/* progress */}
          <div className="mb-fib3">
            <p className="type-caption mb-2 font-medium text-ink-2" aria-live="polite">Step {step + 1} of 3 · {STEPS[step]}</p>
            <ol className="grid grid-cols-3 gap-1.5" aria-label="Steps">
              {STEPS.map((s, i) => (
                <li key={s} aria-current={i === step ? "step" : undefined} className="h-1.5 overflow-hidden rounded-full bg-surface-2">
                  <span className={cn("block h-full rounded-full bg-accent-600 transition-[width] duration-(--duration-slow) ease-(--ease-out-soft)", i <= step ? "w-full" : "w-0")} />
                  <span className="sr-only">{s}{i < step ? ", done" : ""}</span>
                </li>
              ))}
            </ol>
          </div>

          <form onSubmit={start}>
            <div ref={track} className="relative flex snap-x snap-mandatory overflow-x-auto scrollbar-none">
              <fieldset ref={(n) => { panels.current[0] = n }} tabIndex={-1} aria-labelledby="onb-step-0" className={panel}>
                <DietArt className="mx-auto h-36 w-auto" />
                <div className="space-y-1">
                  <h2 id="onb-step-0" className="type-section">I eat</h2>
                  <p className="type-subhead text-ink-2">Every dish you see is checked against this.</p>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  {DIETS.map((d) => {
                    const on = diet === d.value
                    return (
                      <button type="button" key={d.value} aria-pressed={on} aria-label={d.label} aria-describedby={`diet-${d.value}`} onClick={() => setDiet(d.value)}
                              className={cn("flex flex-col items-start gap-0.5 rounded-[16px] p-3.5 text-left transition duration-(--duration-fast)",
                                            on ? "bg-accent-50 ring-2 ring-accent-600" : "bg-surface hover:bg-surface-2")}>
                        <span className="type-headline flex w-full items-center justify-between">{d.label}{on && <Check className="size-4 text-accent-600" aria-hidden />}</span>
                        <span id={`diet-${d.value}`} className="type-caption text-ink-2">{DIET_NOTE[d.value]}</span>
                      </button>
                    )
                  })}
                </div>
                <div className="flex justify-end">
                  <button type="button" className={next} onClick={() => go(1)}>Next<ArrowRight className="size-4" aria-hidden /></button>
                </div>
              </fieldset>

              <fieldset ref={(n) => { panels.current[1] = n }} tabIndex={-1} aria-labelledby="onb-step-1" className={panel}>
                <AllergyArt className="mx-auto h-36 w-auto" />
                <div className="space-y-1">
                  <h2 id="onb-step-1" className="type-section">Any allergies?</h2>
                  <p className="type-subhead text-ink-2">Optional. Dishes whose names suggest an allergen are blocked too, marked &ldquo;may contain&rdquo;.</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  {ALLERGENS.map((a) => {
                    const on = allergens.includes(a.value)
                    return (
                      <button type="button" key={a.value} aria-pressed={on} className={pill(on)} onClick={() => toggle(a.value)}>
                        {on && <Check className="size-4" aria-hidden />}{a.label}
                      </button>
                    )
                  })}
                </div>
                <div className="flex items-center justify-between">
                  <button type="button" className={back} onClick={() => go(0)}><ArrowLeft className="size-4" aria-hidden />Back</button>
                  <button type="button" className={next} onClick={() => go(2)}>{allergens.length ? "Next" : "None, next"}<ArrowRight className="size-4" aria-hidden /></button>
                </div>
              </fieldset>

              <fieldset ref={(n) => { panels.current[2] = n }} tabIndex={-1} aria-labelledby="onb-step-2" className={panel}>
                <CityArt className="mx-auto h-36 w-auto" />
                <div className="space-y-1">
                  <h2 id="onb-step-2" className="type-section">Deliver in</h2>
                  <p className="type-subhead text-ink-2">Restaurants in your city, with the full delivered price.</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  {CITIES.map((c) => (
                    <button type="button" key={c} aria-pressed={city === c} className={pill(city === c)} onClick={() => setCity(c)}>
                      <MapPin className="size-4" aria-hidden />{c}
                    </button>
                  ))}
                </div>
                {error && <p role="alert" className="type-subhead text-blocked">{error}</p>}
                <div className="flex items-center justify-between gap-2">
                  <button type="button" className={back} onClick={() => go(1)}><ArrowLeft className="size-4" aria-hidden />Back</button>
                  <button type="submit" className={next} disabled={busy}>
                    {busy ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <ShieldCheck className="size-4" aria-hidden />}{signedIn ? "Show me safe food" : "Continue"}
                  </button>
                </div>
              </fieldset>
            </div>
          </form>

    </EntryLayout>
  )
}

/** /onboarding: the form once the session is known to need it (AppShell moves every other stage on). */
export function OnboardingStep() {
  const { stage } = useSession()
  return stage === "onboard" ? <Onboarding signedIn /> : <main className="min-h-dvh bg-white" aria-busy="true" aria-label="Loading" />
}

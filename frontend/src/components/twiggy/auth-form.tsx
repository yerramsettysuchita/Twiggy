"use client"
/**
 * Sign up and log in: the step after the 3 onboarding questions, on the same layout, and the only ways into Twiggy.
 * - Sign up: name, email, password. The held answers go with the new account; the email code comes next.
 * - Sign up also asks for an Indian mobile number (the delivery partner calls it; services/phone_auth.py).
 * - Log in: password, or passwordless with a 6 digit code by email (the same email carries a one-tap magic link).
 *   By phone only with the judges' test number (its code is published below and never texted): Twiggy has no SMS
 *   provider, so any other number is told so plainly instead of waiting for a code that cannot arrive.
 *   Every code screen says where the code went, offers "Resend code" after 30 seconds and "Wrong ...? Change it",
 *   and in local development links to the dev outbox (code-bits.tsx).
 *   With held answers that differ from the account's saved passport, /passport asks which to keep.
 * - The shared sample account for judges, one tap (a normal sign in, normal rate limits and lockouts).
 * Errors from the API are generic on purpose (no account probing). After success AppShell sends the account to its
 * next step, then back to the page that asked for a sign in (?next=, checked by lib/access.ts).
 */
import { useEffect, useState } from "react"
import Link from "next/link"
import { useSearchParams } from "next/navigation"
import { Pencil } from "lucide-react"
import { Button } from "@/components/ds/button"
import { Field, FormNote, TextInput } from "@/components/ds/field"
import { ALLERGENS, api, DIETS, errorOf } from "@/lib/api/client"
import { nextFrom, withNext } from "@/lib/access"
import type { Answers } from "@/lib/passport"
import { SAMPLE_EMAIL, SAMPLE_PASSWORD } from "@/lib/sample-account"
import { useSession } from "@/lib/session"
import { cn } from "@/lib/utils"
import { DevOutboxLink, ResendCode } from "./code-bits"
import { EntryLayout, EntryTitle, entryLink } from "./entry-layout"

export function AuthForm({ mode }: { mode: "login" | "signup" }) {
  const { login, signup, adopt, answers } = useSession()
  const params = useSearchParams()
  const next = nextFrom(params)
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [name, setName] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [byCode, setByCode] = useState(false)
  const [codeSent, setCodeSent] = useState<{ message: string; via?: string } | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [code, setCode] = useState("")
  const [how, setHow] = useState<"password" | "email" | "phone">("password")
  const [phone, setPhone] = useState("")
  const phoneOk = isIndianMobile(phone)

  /** the judges' test number goes on to its code screen; any other number hears that texting is off */
  async function requestPhone() {
    setError(null); setNotice(null)
    const { data, error } = await api.POST("/api/auth/phone/request", { body: { phone } })
    if (!data) return setError(errorOf(error).message)
    const d = data as { message: string; test_number: boolean }
    if (d.test_number) setCodeSent({ message: d.message })
    else setNotice(d.message)
  }

  async function requestEmailCode() {
    setError(null); setNotice(null)
    const { data, error } = await api.POST("/api/auth/otp/request", { body: { email } })
    if (!data) return setError(errorOf(error).message)
    const d = data as { message: string; via?: string }
    setCodeSent({ message: d.message, via: d.via })
  }

  /** "Wrong ...? Change it": back to the address or number, nothing sent is kept */
  function changeTarget() {
    setCodeSent(null); setCode(""); setError(null); setNotice(null)
  }

  async function submitPhone(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    if (!codeSent) {
      setBusy(false)
      return requestPhone()
    }
    const { data, error } = await api.POST("/api/auth/phone/verify", { body: { phone, code } })
    setBusy(false)
    if (!data) return setError(errorOf(error).message)
    await adopt(data.token)
  }

  async function submitCode(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    if (!codeSent) {
      setBusy(false)
      return requestEmailCode()
    }
    const { data, error } = await api.POST("/api/auth/otp/verify", { body: { email, code } })
    setBusy(false)
    if (!data) return setError(errorOf(error).message)
    await adopt(data.token)
  }

  async function submit(e: React.FormEvent) {
    if (mode === "login" && how === "phone") return submitPhone(e)
    if (byCode) return submitCode(e)
    e.preventDefault()
    if (mode === "signup" && !phoneOk) return setError("Enter a 10 digit Indian mobile number (it starts with 6, 7, 8 or 9).")
    setBusy(true)
    setError(null)
    const err = mode === "login" ? await login(email, password) : await signup({ email, password, name, phone })
    setBusy(false)
    if (err) setError(err)
  }

  async function trySample() {
    setEmail(SAMPLE_EMAIL)
    setPassword(SAMPLE_PASSWORD)
    setByCode(false)
    setHow("password")
    setBusy(true)
    setError(null)
    const err = await login(SAMPLE_EMAIL, SAMPLE_PASSWORD)
    setBusy(false)
    if (err) setError(err)
  }

  const tab = "flex h-11 flex-1 items-center justify-center rounded-full text-[15px] font-semibold transition-colors duration-(--duration-fast)"
  return (
    <EntryLayout below={mode === "login" ? <SampleAccount onUse={trySample} busy={busy} /> : undefined}>
      <nav aria-label="Sign up or log in" className="mb-fib3 short:mb-fib2 flex gap-1 rounded-full bg-surface p-1">
        <Link href={withNext("/signup", next)} aria-current={mode === "signup" ? "page" : undefined}
              className={cn(tab, mode === "signup" ? "bg-white text-ink shadow-(--shadow-card)" : "text-ink-2 hover:text-ink")}>Sign up</Link>
        <Link href={withNext("/login", next)} aria-current={mode === "login" ? "page" : undefined}
              className={cn(tab, mode === "login" ? "bg-white text-ink shadow-(--shadow-card)" : "text-ink-2 hover:text-ink")}>Log in</Link>
      </nav>
      <EntryTitle title={mode === "login" ? "Welcome back" : "Create your account"}
                  lead={mode === "login" ? "Your Food Safety Passport, addresses and orders are waiting."
                                         : "Then a 6 digit code by email, and where to deliver."} />
      {answers && <AnswersNote answers={answers} />}
      <form onSubmit={submit} className="space-y-fib2" noValidate>
        {/* sign up on a desktop: name and mobile side by side, so the whole form fits a 1366x768 laptop window */}
        {mode === "signup" && (
          <div className="grid gap-fib2 lg:grid-cols-2 lg:items-start">
            <Field id="name" label="Name">
              <TextInput id="name" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />
            </Field>
            <PhoneField value={phone} onChange={setPhone} hint="10 digits, India only. Your delivery partner calls it." />
          </div>
        )}
        {codeSent ? (
          <div className="space-y-1">
            <FormNote tone="ok">{codeSent.message}</FormNote>
            <p className="type-subhead text-ink-2">
              {how === "phone" ? "Wrong number?" : "Wrong email?"}{" "}
              <button type="button" className={entryLink} onClick={changeTarget}>Change it</button>
            </p>
          </div>
        ) : mode === "login" && how === "phone" ? (
          <PhoneField value={phone} onChange={(v) => { setPhone(v); setNotice(null) }} />
        ) : (
          <Field id="email" label="Email">
            <TextInput id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
          </Field>
        )}
        {byCode || (mode === "login" && how === "phone") ? (
          codeSent && (
            <Field id="code" label="6 digit code">
              <TextInput id="code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} autoFocus
                         onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} className="num text-center text-xl tracking-[0.4em]" />
            </Field>
          )
        ) : (
          <Field id="password" label="Password" hint={mode === "signup" ? "At least 8 characters." : undefined}>
            <TextInput id="password" type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)}
                       autoComplete={mode === "login" ? "current-password" : "new-password"} aria-describedby={mode === "signup" ? "password-hint" : undefined} />
            {mode === "login" && <Link href="/reset" className={`${entryLink} ml-auto block w-fit type-subhead`}>Forgot password?</Link>}
          </Field>
        )}
        {notice && <FormNote tone="note">{notice}</FormNote>}
        {error && <FormNote tone="error">{error}</FormNote>}
        <Button type="submit" size="lg" block loading={busy}
                disabled={how === "phone" && mode === "login"
                  ? !phoneOk || (!!codeSent && code.length !== 6)
                  : !email || (byCode ? !!codeSent && code.length !== 6 : password.length < (mode === "signup" ? 8 : 1)) || (mode === "signup" && !phone)}>
          {mode === "signup" ? "Create account"
            : how === "phone" ? (codeSent ? "Sign in with code" : "Get a code")
            : !byCode ? "Log in" : codeSent ? "Sign in with code" : "Email me a code"}
        </Button>
        {codeSent && <ResendCode onResend={how === "phone" ? requestPhone : requestEmailCode} />}
        {codeSent && how === "email" && <DevOutboxLink via={codeSent.via} to={email.trim().toLowerCase()} />}
        {mode === "login" && (
          <div className="grid gap-1">
            {(["password", "email", "phone"] as const).filter((m) => m !== how).map((m) => (
              <Button key={m} type="button" variant="ghost" block
                      onClick={() => { setHow(m); setByCode(m === "email"); changeTarget() }}>
                {m === "password" ? "Use my password instead" : m === "email" ? "Sign in with an email code" : "Sign in with your phone"}
              </Button>
            ))}
          </div>
        )}
      </form>
    </EntryLayout>
  )
}

/** Indian mobile: +91 / 91 / 0 prefix optional, then 10 digits starting 6-9 (the server checks the same rule). */
export function isIndianMobile(raw: string): boolean {
  let d = raw.replace(/[\s\-().]/g, "")
  if (d.startsWith("+91")) d = d.slice(3)
  else if (d.length === 12 && d.startsWith("91")) d = d.slice(2)
  else if (d.length === 11 && d.startsWith("0")) d = d.slice(1)
  return /^[6-9]\d{9}$/.test(d)
}

export function PhoneField({ value, onChange, hint, id = "phone" }: { value: string; onChange: (v: string) => void; hint?: string; id?: string }) {
  const bad = value.length >= 10 && !isIndianMobile(value)
  return (
    <Field id={id} label="Mobile number" hint={bad ? "That does not look like an Indian mobile number (10 digits, starts with 6 to 9)." : hint}>
      <div className="flex items-center gap-2">
        <span aria-hidden className="num grid h-12 shrink-0 place-items-center rounded-[14px] bg-surface px-3 text-base text-ink-2">+91</span>
        <TextInput id={id} type="tel" inputMode="tel" autoComplete="tel-national" required maxLength={16} value={value}
                   placeholder="98765 43210" onChange={(e) => onChange(e.target.value)} aria-invalid={bad || undefined}
                   aria-describedby={hint || bad ? `${id}-hint` : undefined} className="num" />
      </div>
    </Field>
  )
}

/** The answers from the 3 questions, held until this step: they go with the new account, or are compared on log in. */
function AnswersNote({ answers }: { answers: Answers }) {
  const diet = DIETS.find((d) => d.value === answers.diet)?.label ?? answers.diet
  const allergies = answers.allergens.length
    ? answers.allergens.map((a) => ALLERGENS.find((x) => x.value === a)?.label ?? a).join(", ")
    : "No allergies"
  return (
    <p className="mb-fib3 flex items-center justify-between gap-fib2 rounded-[16px] bg-surface px-fib2 py-3 type-subhead short:mb-fib2 short:py-2">
      <span className="min-w-0"><span className="block type-caption font-semibold text-ink-2">Your answers</span>{diet} · {allergies} · {answers.city}</span>
      <Link href="/" className="inline-flex shrink-0 items-center gap-1 font-semibold text-accent-600 underline-offset-2 hover:underline">
        <Pencil className="size-3.5" aria-hidden />Change<span className="sr-only"> your answers</span>
      </Link>
    </p>
  )
}

/**
 * The shared sample account for judges (backend/app/services/sample_account.py keeps it verified, with a sensible
 * profile and a saved Home address, and restores it on every start). A normal sign in: same rate limits and lockouts.
 */
function SampleAccount({ onUse, busy }: { onUse: () => void; busy: boolean }) {
  const [test, setTest] = useState<{ phone: string | null; code: string | null } | null>(null)
  useEffect(() => {
    void api.GET("/api/auth/phone/test").then(({ data }) => setTest((data as { phone: string | null; code: string | null }) ?? null))
  }, [])
  return (
    <section aria-labelledby="sample-title" className="rounded-[20px] bg-surface p-fib3 text-left">
      <h2 id="sample-title" className="type-headline text-ink">Try the sample account</h2>
      <p className="mt-1 type-subhead text-ink-2">Vegetarian, allergic to peanuts, home in Bengaluru. Shared by everyone who tries it.</p>
      <dl className="mt-fib2 grid grid-cols-[auto_1fr] gap-x-fib2 gap-y-1 type-subhead">
        <dt className="text-ink-2">Email</dt><dd className="num select-all font-medium text-ink">{SAMPLE_EMAIL}</dd>
        <dt className="text-ink-2">Password</dt><dd className="num select-all font-medium text-ink">{SAMPLE_PASSWORD}</dd>
        {test?.phone && <>
          <dt className="text-ink-2">Test phone</dt><dd className="num select-all font-medium text-ink">{test.phone}</dd>
          <dt className="text-ink-2">Phone code</dt><dd className="num select-all font-medium text-ink">{test.code}</dd>
        </>}
      </dl>
      {test?.phone && <p className="mt-1 type-caption text-ink-2">The test number never receives a text: tap &ldquo;Sign in with your phone&rdquo;, enter the test phone, then type the phone code above. It is the only number that can sign in by phone while Twiggy has no text messages.</p>}
      <Button type="button" variant="secondary" block className="mt-fib2" disabled={busy} onClick={onUse}>Log in with the sample account</Button>
    </section>
  )
}

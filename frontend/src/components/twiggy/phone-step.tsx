"use client"
/**
 * /phone: an account without a mobile number adds one here (accounts made before numbers were asked, at their next
 * login; it is also reachable from the profile to change the number with ?change=1). PUT /api/me/phone checks it
 * (+91, 10 digits) and saves it. Twiggy has no SMS provider, so there is no code screen (a code that can never
 * arrive was a dead end in the owner's test): the number is saved as "not verified", one line says so, and the
 * account moves on. The account is already proven by its email code; the delivery partner still sees the number.
 */
import { useState } from "react"
import { useRouter, useSearchParams } from "next/navigation"
import { Button } from "@/components/ds/button"
import { FormNote } from "@/components/ds/field"
import { nextFrom } from "@/lib/access"
import { api, errorOf } from "@/lib/api/client"
import { useSession } from "@/lib/session"
import { prettyPhone } from "@/lib/utils"
import { isIndianMobile, PhoneField } from "./auth-form"
import { EntryLayout, EntryTitle, entryLink } from "./entry-layout"
import { NotVerifiedChip } from "./not-verified"

export function PhoneStep() {
  const { refresh, logout } = useSession()
  const router = useRouter()
  const params = useSearchParams()
  const changing = params.get("change") === "1"
  const [phone, setPhone] = useState("")
  const [saved, setSaved] = useState<{ message: string; phone: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function done() {
    await refresh()  // the profile now has a number; AppShell sends the account to any step still missing
    router.replace(changing ? "/profile" : nextFrom(params))
  }

  async function save(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true); setError(null)
    const { data, error } = await api.PUT("/api/me/phone", { body: { phone } })
    setBusy(false)
    if (!data) return setError(errorOf(error).message)
    const d = data as { message: string; verified: boolean; phone: string }
    if (d.verified) return done()
    setSaved({ message: d.message, phone: d.phone })  // no texting: saved, not verified, said in one line
  }

  return (
    <EntryLayout below={changing ? undefined : <>Not you? <button type="button" className={entryLink} onClick={() => void logout()}>Log out</button></>}>
      <EntryTitle title={changing ? "Change your mobile number" : "Add your mobile number"}
                  lead="Your delivery partner calls this number about your order." />
      {saved ? (
        <div className="space-y-fib2">
          <div className="flex flex-wrap items-center gap-2"><NotVerifiedChip why={saved.message} /></div>
          <p className="type-subhead text-ink-2">
            Saved: <span className="num font-semibold text-ink">{prettyPhone(saved.phone)}</span>. Wrong number?{" "}
            <button type="button" className={entryLink} onClick={() => setSaved(null)}>Change it</button>
          </p>
          <Button size="lg" block autoFocus onClick={() => void done()}>Continue</Button>
        </div>
      ) : (
        <form onSubmit={save} className="space-y-fib2" noValidate>
          <PhoneField value={phone} onChange={setPhone} hint="10 digits, India only." />
          {error && <FormNote tone="error">{error}</FormNote>}
          <Button type="submit" size="lg" block loading={busy} disabled={!isIndianMobile(phone)}>Save number</Button>
        </form>
      )}
    </EntryLayout>
  )
}

"use client"
/**
 * /verify: the 6 digit code sent at sign up (POST /api/auth/email/verify). Until it is entered the server refuses
 * every menu, cart and order for this account (EMAIL_NOT_VERIFIED). The screen says where the code went (GET
 * /api/auth/email/status: the inbox, or the dev outbox in local development, with a link to it there). "Resend code"
 * waits 30 seconds; "Wrong email? Change it" swaps the address before it is verified (POST /api/auth/email/change,
 * a new code goes to the new address); "Not you?" signs out. AppShell moves the account on once verified.
 */
import { useEffect, useState } from "react"
import { Button } from "@/components/ds/button"
import { Field, FormNote, TextInput } from "@/components/ds/field"
import { Skeleton } from "@/components/ds/skeleton"
import { api, errorOf } from "@/lib/api/client"
import { useSession } from "@/lib/session"
import { DevOutboxLink, ResendCode } from "./code-bits"
import { EntryLayout, EntryTitle, entryLink } from "./entry-layout"

type Status = { email: string; via: string; message: string }

export function VerifyForm() {
  const { profile, stage, refresh, logout } = useSession()
  const [code, setCode] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [status, setStatus] = useState<Status | null>(null)
  const [changing, setChanging] = useState(false)
  const [newEmail, setNewEmail] = useState("")
  const ready = stage === "verify" && !!profile

  useEffect(() => {
    if (!ready) return
    void api.GET("/api/auth/email/status").then(({ data }) => { if (data) setStatus(data as Status) })
  }, [ready, profile?.email])

  async function verify(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    const { data, error } = await api.POST("/api/auth/email/verify", { body: { code } })
    if (!data) {
      setBusy(false)
      return setError(errorOf(error).message)
    }
    await refresh() // email_verified is now true: AppShell continues to the next step
  }

  async function resend() {
    setError(null)
    const { data, error } = await api.POST("/api/auth/email/verify/request")
    if (data) setStatus(data as Status)
    else setError(errorOf(error).message)
  }

  async function change(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    const { data, error } = await api.POST("/api/auth/email/change", { body: { email: newEmail } })
    setBusy(false)
    if (!data) return setError(errorOf(error).message)
    setStatus(data as Status)
    setChanging(false)
    setCode("")
    await refresh() // the profile now carries the new address
  }

  return (
    <EntryLayout below={<>Not you? <button type="button" className={entryLink} onClick={() => void logout()}>Log out</button></>}>
      <EntryTitle title={changing ? "Change your email" : "Check your email"}
                  lead={!ready ? "Loading your account…" : changing
                    ? <>A new code goes to the new address. Now: <strong className="font-semibold text-ink">{profile.email}</strong></>
                    : undefined} />
      {changing ? (
        <form onSubmit={change} className="space-y-fib2" noValidate>
          <Field id="new-email" label="Your email">
            <TextInput id="new-email" type="email" autoComplete="email" value={newEmail} autoFocus onChange={(e) => setNewEmail(e.target.value)} />
          </Field>
          {error && <FormNote tone="error">{error}</FormNote>}
          <Button type="submit" size="lg" block loading={busy} disabled={!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(newEmail)}>Send the code here</Button>
          <Button type="button" variant="ghost" block onClick={() => { setChanging(false); setError(null) }}>Keep {profile?.email}</Button>
        </form>
      ) : (
        <form onSubmit={verify} className="space-y-fib2" noValidate>
          {ready && (
            <div className="space-y-1">
              {status ? <FormNote tone="ok">{status.message}</FormNote> : <Skeleton className="h-12 w-full rounded-[14px]" />}
              <p className="type-subhead text-ink-2">
                Wrong email? <button type="button" className={entryLink} onClick={() => { setChanging(true); setNewEmail(""); setError(null) }}>Change it</button>
              </p>
            </div>
          )}
          <Field id="code" label="6 digit code">
            <TextInput id="code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} autoFocus
                       onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} className="num text-center text-xl tracking-[0.4em]" />
          </Field>
          {error && <FormNote tone="error">{error}</FormNote>}
          <Button type="submit" size="lg" block loading={busy} disabled={code.length !== 6 || !ready}>Verify email</Button>
          {ready && <ResendCode key={status?.email} onResend={resend} />}
          {ready && <DevOutboxLink via={status?.via} to={status?.email ?? profile.email} />}
        </form>
      )}
    </EntryLayout>
  )
}

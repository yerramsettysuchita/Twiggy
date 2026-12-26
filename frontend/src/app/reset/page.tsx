"use client"
/**
 * Password reset. Without a token: ask for the email (same answer whether an account exists).
 * With ?token= from the email: choose a new password (single use, 15 minutes; other devices are signed out).
 */
import { Suspense, useState } from "react"
import Link from "next/link"
import { useSearchParams } from "next/navigation"
import { Button } from "@/components/ds/button"
import { Field, FormNote, TextInput } from "@/components/ds/field"
import { EntryLayout, EntryTitle, entryLink } from "@/components/twiggy/entry-layout"
import { api, errorOf } from "@/lib/api/client"

function Reset() {
  const token = useSearchParams().get("token")
  const [value, setValue] = useState("")
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    const { data, error } = token
      ? await api.POST("/api/auth/password/reset", { body: { token, password: value } })
      : await api.POST("/api/auth/password/forgot", { body: { email: value } })
    setBusy(false)
    setMsg(data ? { ok: true, text: (data as { message: string }).message } : { ok: false, text: errorOf(error).message })
  }
  return (
    <form onSubmit={submit} className="space-y-fib2" noValidate>
      <Field id="v" label={token ? "New password" : "Email"} hint={token ? "At least 8 characters." : undefined}>
        <TextInput id="v" type={token ? "password" : "email"} autoComplete={token ? "new-password" : "email"} value={value}
                   onChange={(e) => setValue(e.target.value)} aria-describedby={token ? "v-hint" : undefined} />
      </Field>
      {msg && <FormNote tone={msg.ok ? "ok" : "error"}>{msg.text}</FormNote>}
      <Button type="submit" size="lg" block loading={busy} disabled={token ? value.length < 8 : !value}>
        {token ? "Set new password" : "Email me a reset link"}
      </Button>
    </form>
  )
}

export default function ResetPage() {
  return (
    <EntryLayout below={<Link href="/login" className={entryLink}>Back to sign in</Link>}>
      <EntryTitle title="Reset your password" lead="We email a single-use link that works for 15 minutes." />
      <Suspense><Reset /></Suspense>
    </EntryLayout>
  )
}

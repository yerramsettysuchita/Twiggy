"use client"
/** One-tap sign-in from the emailed link: the token is single use and expires 10 minutes after it was sent. */
import { Suspense, useEffect, useRef, useState } from "react"
import Link from "next/link"
import { useSearchParams } from "next/navigation"
import { Spinner } from "@/components/ds/button"
import { FormNote } from "@/components/ds/field"
import { EntryLayout, EntryTitle, entryLink } from "@/components/twiggy/entry-layout"
import { api, errorOf } from "@/lib/api/client"
import { useSession } from "@/lib/session"

function Magic() {
  const token = useSearchParams().get("token") ?? ""
  const { adopt } = useSession()
  const [error, setError] = useState<string | null>(null)
  const once = useRef(false)
  useEffect(() => {
    if (once.current) return // React dev mode runs effects twice; the link works once
    once.current = true
    void api.POST("/api/auth/magic", { body: { token } }).then(async ({ data, error }) => {
      if (!data) return setError(errorOf(error).message)
      await adopt(data.token) // AppShell then continues to the account's next step
    })
  }, [token, adopt])
  return error
    ? <div className="space-y-fib2"><FormNote tone="error">{error}</FormNote>
        <Link href="/login" className={entryLink}>Back to sign in</Link></div>
    : <p className="flex items-center gap-2 type-subhead text-ink-2" role="status"><Spinner className="size-5 text-accent-600" />Signing you in…</p>
}

export default function MagicPage() {
  return (
    <EntryLayout>
      <EntryTitle title="Sign in link" lead="One tap, single use, valid for 10 minutes." />
      <Suspense><Magic /></Suspense>
    </EntryLayout>
  )
}

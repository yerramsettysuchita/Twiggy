"use client"
/**
 * Development mailbox: when no email provider key is set, emails are stored instead of sent and shown here.
 * The API returns 404 in production (APP_ENV=production), so this page shows nothing there.
 * The code screens' "Open dev outbox" link (local development only) opens /dev/mailbox?email=<address>: the page
 * then reads that address's mail at once.
 */
import { useEffect, useState } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { api } from "@/lib/api/client"

type Mail = { subject: string; body: string; at: string }

export default function DevMailbox() {
  const [email, setEmail] = useState("")
  const [mails, setMails] = useState<Mail[] | null>(null)
  const [off, setOff] = useState(false)
  async function read(address: string) {
    const { data, response } = await api.GET("/api/dev/mailbox", { params: { query: { email: address } } })
    setOff(response.status === 404)
    setMails((data as Mail[] | undefined) ?? [])
  }
  function load(e: React.FormEvent) {
    e.preventDefault()
    void read(email)
  }
  useEffect(() => {
    const asked = new URLSearchParams(window.location.search).get("email")
    if (!asked) return
    void Promise.resolve().then(() => { setEmail(asked); return read(asked) })
  }, [])
  return (
    <main className="mx-auto max-w-2xl space-y-fib2 px-fib2 py-fib3">
      <h1 className="font-display text-2xl font-semibold">Dev mailbox</h1>
      <p className="text-sm text-muted-foreground">Emails that would have been sent while no email provider is configured. Disabled in production.</p>
      <form onSubmit={load} className="flex gap-2">
        <label htmlFor="mb" className="sr-only">Email address</label>
        <Input id="mb" type="email" value={email} onChange={(e) => setEmail(e.target.value)} className="h-11" placeholder="you@example.com" />
        <Button type="submit" className="h-11">Open</Button>
      </form>
      {off && <p role="status" className="text-sm">The dev mailbox is off on this server (production).</p>}
      <ul className="space-y-fib1">
        {mails?.map((m, i) => (
          <li key={i} className="rounded-md border bg-card p-fib2">
            <p className="font-semibold">{m.subject}</p>
            <p className="num text-xs text-muted-foreground">{new Date(m.at).toLocaleString("en-IN")}</p>
            <pre className="mt-2 whitespace-pre-wrap break-words font-sans text-sm">{m.body}</pre>
          </li>
        ))}
      </ul>
    </main>
  )
}

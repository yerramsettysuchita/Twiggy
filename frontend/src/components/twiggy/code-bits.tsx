"use client"
/**
 * Pieces every code screen shares (the email code after sign up, the email sign-in code, the judges' test phone):
 * - ResendCode: "Resend code" after a 30 second countdown, started when the screen opens (a code was just sent) and
 *   again after each resend. The server keeps its own send limits; the countdown only stops impatient double taps.
 * - DevOutboxLink: local development only. Shown when the server says this code went to the dev outbox
 *   (via "dev_outbox", which a production server never answers), and opens /dev/mailbox for that address.
 */
import { useEffect, useRef, useState } from "react"
import { Button } from "@/components/ds/button"

export const RESEND_SECONDS = 30

export function ResendCode({ onResend, disabled = false }: { onResend: () => Promise<void> | void; disabled?: boolean }) {
  const [left, setLeft] = useState(RESEND_SECONDS)
  const [round, setRound] = useState(0)
  const [sending, setSending] = useState(false)
  const deadline = useRef(0)
  // counts down to a fixed moment, not tick by tick, so a throttled background tab still opens it on time
  useEffect(() => {
    deadline.current = Date.now() + RESEND_SECONDS * 1000
    const t = setInterval(() => {
      const s = Math.max(0, Math.ceil((deadline.current - Date.now()) / 1000))
      setLeft(s)
      if (s === 0) clearInterval(t)
    }, 250)
    return () => clearInterval(t)
  }, [round])
  async function resend() {
    setSending(true)
    await onResend()
    setSending(false)
    setLeft(RESEND_SECONDS)
    setRound((r) => r + 1)
  }
  return (
    <Button type="button" variant="ghost" block disabled={disabled || sending || left > 0} onClick={() => void resend()}>
      {left > 0
        ? <>Resend code in <span className="num" aria-hidden>0:{String(left).padStart(2, "0")}</span><span className="sr-only">{left} seconds</span></>
        : sending ? "Sending…" : "Resend code"}
    </Button>
  )
}

export function DevOutboxLink({ via, to }: { via?: string | null; to: string }) {
  if (via !== "dev_outbox") return null
  return (
    <p className="text-center type-caption text-ink-2">
      <a href={`/dev/mailbox?email=${encodeURIComponent(to)}`} target="_blank" rel="noopener"
         className="inline-flex min-h-6 items-center font-semibold text-accent-700 underline-offset-2 hover:underline">
        Open dev outbox<span className="sr-only"> (local development, opens in a new tab)</span>
      </a>
      <span aria-hidden> · local development only</span>
    </p>
  )
}

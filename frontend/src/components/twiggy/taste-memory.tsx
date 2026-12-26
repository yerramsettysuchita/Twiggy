"use client"
/**
 * Taste memory (G2), in the Food passport: may past orders feed "your usual" (for you, Genie and connected apps)?
 * Off = order_history answers as if there were no history. Erase = memory starts again from now; the orders stay in
 * Your orders for bills and refunds. Both need your own login: an assistant key gets 403 (routes.py _account_owner).
 */
import { useState } from "react"
import { Brain, Eraser } from "lucide-react"

import { Button } from "@/components/ds/button"
import { FormNote } from "@/components/ds/field"
import { api, errorOf } from "@/lib/api/client"
import { useSession } from "@/lib/session"

export function TasteMemory() {
  const { profile, update, refresh } = useSession()
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ tone: "note" | "error"; text: string } | null>(null)
  if (!profile) return null
  const on = profile.remember_taste !== false

  async function toggle(next: boolean) {
    setNote(null)
    const err = await update({ remember_taste: next })
    if (err) setNote({ tone: "error", text: err })
  }
  async function erase() {
    setBusy(true)
    const { data, error } = await api.POST("/api/me/taste/erase")
    setBusy(false)
    setAsking(false)
    if (error || !data) return setNote({ tone: "error", text: errorOf(error).message })
    setNote({ tone: "note", text: `${data.orders_forgotten} past ${data.orders_forgotten === 1 ? "order" : "orders"} forgotten. ${data.note}` })
    void refresh()
  }

  return (
    <section aria-labelledby="taste-h" className="space-y-fib2 rounded-card bg-white p-fib3 shadow-(--shadow-card)">
      <h3 id="taste-h" className="flex items-center gap-2 type-headline"><Brain className="size-5 text-accent-600" aria-hidden />Taste memory</h3>
      <label className="flex cursor-pointer items-start gap-3 type-subhead">
        <input type="checkbox" role="switch" checked={on} onChange={(e) => void toggle(e.target.checked)}
               className="mt-0.5 size-5 shrink-0 accent-accent-600" />
        <span>
          <span className="block font-semibold">Remember what I order</span>
          <span className="block type-caption text-ink-2">
            Powers &ldquo;your usual&rdquo; for you, Genie and connected apps. Off means they see no past orders.
            Incognito orders are never remembered.
          </span>
        </span>
      </label>
      {asking ? (
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Confirm erase">
          <p className="w-full type-subhead">Forget every past order for &ldquo;your usual&rdquo;? Your orders, bills and refunds stay.</p>
          <Button variant="secondary" size="sm" loading={busy} onClick={() => void erase()}><Eraser aria-hidden />Yes, erase</Button>
          <Button variant="ghost" size="sm" onClick={() => setAsking(false)}>Keep it</Button>
        </div>
      ) : (
        <Button variant="tertiary" size="sm" onClick={() => { setNote(null); setAsking(true) }}><Eraser aria-hidden />Erase taste memory</Button>
      )}
      {profile.taste_reset_at && !asking && (
        <p className="type-caption text-ink-2">
          Remembering orders since {new Date(profile.taste_reset_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}.
        </p>
      )}
      {note && <FormNote tone={note.tone}>{note.text}</FormNote>}
    </section>
  )
}

"use client"
/**
 * Report a problem with an order: wrong item, missing item, late, or quality. POST /api/orders/{id}/issues calls
 * the same commerce function as the MCP report_issue tool (services/orders.py report_issue). The report is stored
 * on the order and recorded in the user's activity log ("What the AI did"). Not offered on a cancelled order:
 * the server refuses that too.
 */
import { useState } from "react"
import { Flag, ShieldAlert } from "lucide-react"
import { Button } from "@/components/ds/button"
import { api, errorOf, type Schemas } from "@/lib/api/client"
import { cn } from "@/lib/utils"

const TYPES = [
  { value: "wrong_item", label: "Wrong item" },
  { value: "missing_item", label: "Missing item" },
  { value: "late", label: "Late" },
  { value: "quality", label: "Quality" },
] as const
type IssueType = (typeof TYPES)[number]["value"]

export function ReportIssue({ orderId }: { orderId: string }) {
  const [open, setOpen] = useState(false)
  const [type, setType] = useState<IssueType | null>(null)
  const [note, setNote] = useState("")
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function send() {
    if (!type) return
    setBusy(true)
    setError(null)
    const { data, error } = await api.POST("/api/orders/{order_id}/issues", { params: { path: { order_id: orderId } }, body: { type, note } })
    setBusy(false)
    if (data) setDone(data.message)
    else setError(errorOf(error).message)
  }

  if (done) return <p role="status" className="rounded-[16px] bg-veg-tint px-fib2 py-3 type-subhead text-ink">{done}</p>
  if (!open) {
    return (
      <Button variant="tertiary" size="sm" onClick={() => setOpen(true)}>
        <Flag aria-hidden />Report a problem
      </Button>
    )
  }
  return (
    <fieldset className="space-y-fib2">
      <legend className="type-headline">What went wrong?</legend>
      <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Problem">
        {TYPES.map((t) => (
          <button key={t.value} type="button" role="radio" aria-checked={type === t.value} onClick={() => setType(t.value)}
                  className={cn("h-10 rounded-full px-4 text-sm font-medium transition-colors duration-(--duration-fast)",
                                type === t.value ? "bg-ink text-white" : "bg-white text-ink ring-1 ring-hairline hover:bg-surface")}>
            {t.label}
          </button>
        ))}
      </div>
      <label className="block type-subhead">
        <span className="mb-1 block text-ink-2">Details (optional)</span>
        <textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} rows={3}
                  className="w-full rounded-[16px] bg-white p-3 ring-1 ring-hairline focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-accent-600" />
      </label>
      {error && <p role="alert" className="type-subhead text-nonveg">{error}</p>}
      <div className="flex gap-2">
        <Button size="sm" disabled={!type} loading={busy} onClick={() => void send()}>Send report</Button>
        <Button size="sm" variant="secondary" onClick={() => setOpen(false)}>Cancel</Button>
      </div>
    </fieldset>
  )
}

type Triaged = Schemas["TriageOut"]

/** What the server made of your reports (services/triage.py): allergy concerns first, what is owed and by which
 *  rule, and the words that decided it, so nothing is a black box. */
export function FeedbackTriage({ items }: { items: Triaged[] }) {
  return (
    <section aria-labelledby="triage-h" className="space-y-2">
      <h2 id="triage-h" className="type-headline">Your reports</h2>
      <ul className="space-y-2">
        {items.map((t, i) => {
          const allergy = t.category === "allergy_concern"
          return (
            <li key={i} className={cn("rounded-[16px] p-fib2 type-subhead", allergy ? "bg-blocked-tint" : "bg-white shadow-(--shadow-card)")}>
              <p className="flex items-center gap-1.5 font-semibold">
                {allergy && <ShieldAlert className="size-4 text-nonveg" aria-hidden />}
                {t.label}{allergy && <span className="font-normal"> · flagged first</span>}
                <span className="ml-auto num font-normal text-ink-2">{t.owed_inr ? `₹${t.owed_inr} owed back` : "Nothing automatic"}</span>
              </p>
              {t.text && <p className="text-ink-2">&ldquo;{t.text}&rdquo;</p>}
              <p className="type-caption text-ink-2">Rule: {t.rule}{t.signals.length ? ` · from the words ${t.signals.map((w) => `“${w}”`).join(", ")}` : ""}</p>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

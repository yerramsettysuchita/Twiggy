"use client"
/**
 * Explain my bill: every line of the bill in plain words, in English or Hinglish. GET /api/bill/explain builds the
 * text from the bill data itself (services/explain.py, the same function as the MCP explain_bill tool), never from
 * free LLM text, so each sentence matches the numbers above it. Tap a line to read why it is there.
 * Works for a placed order (orderId) or a previewed one (confirmationId).
 */
import { useEffect, useState } from "react"
import { ChevronDown, HelpCircle } from "lucide-react"
import { api, type Schemas } from "@/lib/api/client"
import { cn, inr, rupees } from "@/lib/utils"

type Explanation = Schemas["BillExplanation"]

export function ExplainBill({ orderId, confirmationId }: { orderId?: string; confirmationId?: string }) {
  const [open, setOpen] = useState(false)
  const [lang, setLang] = useState<"en" | "hinglish">("en")
  const [data, setData] = useState<Explanation | null>(null)
  const [line, setLine] = useState<number | null>(null)

  useEffect(() => {
    if (!open) return
    let live = true
    void api.GET("/api/bill/explain", { params: { query: { order_id: orderId, confirmation_id: confirmationId, language: lang } } })
      .then(({ data }) => { if (live) setData(data ?? null) })
    return () => { live = false }
  }, [open, lang, orderId, confirmationId])

  if (!open) {
    return (
      <button type="button" onClick={() => setOpen(true)}
              className="inline-flex min-h-11 items-center gap-1.5 type-subhead font-semibold text-accent-700 underline-offset-4 hover:underline">
        <HelpCircle className="size-4" aria-hidden />Explain my bill
      </button>
    )
  }
  return (
    <section aria-label="Explain my bill" className="space-y-fib1">
      <div className="flex items-center justify-between gap-2">
        <h3 className="type-headline">Your bill, line by line</h3>
        <div role="radiogroup" aria-label="Language" className="inline-flex rounded-full bg-surface-2 p-1">
          {(["en", "hinglish"] as const).map((l) => (
            <button key={l} role="radio" aria-checked={lang === l} onClick={() => setLang(l)}
                    className={cn("h-8 rounded-full px-3 text-[13px] font-medium", lang === l ? "bg-white shadow-(--shadow-card)" : "text-ink-2")}>
              {l === "en" ? "English" : "Hinglish"}
            </button>
          ))}
        </div>
      </div>
      {!data ? <p className="type-caption text-ink-2">Loading…</p> : (
        <>
          <ul className="divide-y divide-hairline rounded-[16px] bg-white ring-1 ring-hairline">
            {data.lines.map((l, i) => (
              <li key={`${l.label}-${i}`}>
                <button type="button" aria-expanded={line === i} onClick={() => setLine(line === i ? null : i)}
                        className="flex min-h-11 w-full items-center gap-2 px-3 py-2 text-left type-subhead">
                  <span className="min-w-0 flex-1">{l.label}</span>
                  <span className="num">{rupees(l.amount)}</span>
                  <ChevronDown className={cn("size-4 shrink-0 text-ink-2 transition-transform", line === i && "rotate-180")} aria-hidden />
                </button>
                {line === i && <p className="px-3 pb-3 type-caption text-ink">{inr(l.explanation)}</p>}
              </li>
            ))}
          </ul>
          <p className="type-caption text-ink-2">{inr(data.summary)}</p>
          {data.market_comparison && <p className="type-caption text-ink-2">{inr(data.market_comparison)}</p>}
        </>
      )}
    </section>
  )
}

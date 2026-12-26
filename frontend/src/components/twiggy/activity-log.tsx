"use client"
/**
 * "What the AI did": the user's own audit log (GET /api/me/audit), newest first. Every tool call from the web app,
 * Genie or a connected MCP client is recorded by the commerce service (services/audit.py), including blocked
 * attempts with the reason and every confirmation id. Incognito activity is kept out of this view and shown only
 * under "Private activity" (view=private), the same split the server makes.
 * Arguments are shown as data (React escapes them); restaurant text is never rendered here.
 *
 * Owner audit P0.7: the profile shows it in plain words only (no tool names, ids or argument lists; a run of
 * "ignored hidden instructions" events is one line). The full raw log, every event with its tool name, arguments
 * and confirmation id, is on the developer page (`raw`).
 */
import { useEffect, useState } from "react"
import Link from "next/link"
import { Bot, Globe, PlugZap, ShieldX, User, Users } from "lucide-react"
import { EmptyState } from "@/components/ds/empty-state"
import { Skeleton } from "@/components/ds/skeleton"
import { api, type Schemas } from "@/lib/api/client"
import { cn } from "@/lib/utils"

type Event = Schemas["AuditEventOut"]

const WHAT: Record<string, string> = {
  search_restaurants: "Searched restaurants", get_menu: "Opened a menu", view_cart: "Looked at the cart",
  add_to_cart: "Added to the cart", update_cart_item: "Changed the cart", clear_cart: "Emptied the cart",
  preview_order: "Previewed the order", place_order: "Placed the order", cancel_order: "Cancelled the order",
  track_order: "Checked an order", order_history: "Read past orders", explain_bill: "Explained a bill", suggest_for_mood: "Suggested picks for a mood",
  report_issue: "Reported a problem", save_eatlist: "Saved a cart as an eatlist", reorder: "Reordered",
  reorder_eatlist: "Refilled the cart from an eatlist", list_eatlists: "Read your eatlists",
  injection_shield: "Ignored instructions hidden in restaurant text", connect_client: "Connected an app",
  revoke_token: "Revoked an app's key", update_profile: "Changed your profile",
  group_create: "Opened a group order room", group_join: "Someone joined your group order",
  group_add: "A pick was added to the group order", group_remove: "A pick was removed from the group order",
  group_remove_member: "Removed someone from the group order", group_combo: "Suggested a group combo",
  group_checkout: "Moved the group order to your cart", group_placed: "Placed the group order",
  set_phone: "Added a phone number", verify_phone: "Verified your phone number",
  verify_email: "Verified your email", signup: "Created your account", login: "Signed in",
  address_saved: "Saved an address", address_updated: "Updated an address", address_deleted: "Removed an address",
  address_default: "Changed your default address", pay_online: "Started an online payment",
  pay_online_verify: "Paid online", pay_online_abandoned: "An online payment was not completed (pay on delivery instead)",
  handover: "Order handed over", rate_order: "Rated an order", tip_rider: "Tipped your rider",
  rain_report: "Reported rain", push_prompt: "Answered the notifications question",
  set_item_options: "Changed a request to the kitchen", eval_token: "Created a test account",
}
/** The customer's words for an event: a known name, else a neutral line, never the raw tool name. */
export const plain = (tool: string) => WHAT[tool] ?? "Account activity"
/** "ALLERGEN_CONFLICT: Not added: ..." -> "Not added: ..." (the code is for developers). */
export const reasonText = (r: string) => r.replace(/^[A-Z_]{3,}:\s*/, "")
type Row = { e: Event; count: number }
/** Customer view: consecutive "ignored hidden instructions" events become one row with a count. */
function grouped(events: Event[]): Row[] {
  const out: Row[] = []
  for (const e of events) {
    const last = out.at(-1)
    if (last && e.tool === "injection_shield" && last.e.tool === "injection_shield") last.count++
    else out.push({ e, count: 1 })
  }
  return out
}
const WHO: Record<string, { label: string; icon: typeof User }> = {
  web: { label: "You", icon: User }, genie: { label: "Genie", icon: Bot }, mcp: { label: "MCP client", icon: PlugZap },
  system: { label: "Twiggy", icon: Globe }, group: { label: "Group room", icon: Users },
}
const SHOWN_ARGS = ["query", "cuisine", "mode", "dish_id", "quantity", "max_total", "order_id", "type", "restaurant_id",
  "name", "when", "client", "member"]

function argsLine(args: Record<string, unknown>): string {
  return SHOWN_ARGS.filter((k) => args[k] !== undefined && args[k] !== null && args[k] !== "")
    .map((k) => `${k.replaceAll("_", " ")}: ${String(args[k])}`).join(" · ")
}

export function ActivityLog({ raw = false }: { raw?: boolean }) {
  const [view, setView] = useState<"normal" | "private">("normal")
  const [events, setEvents] = useState<Event[] | null>(null)
  useEffect(() => {
    let live = true
    void api.GET("/api/me/audit", { params: { query: { limit: 100, view } } }).then(({ data }) => { if (live) setEvents(data ?? []) })
    return () => { live = false }
  }, [view])

  return (
    <div className="space-y-fib2">
      <div role="tablist" aria-label="Which activity" className="inline-flex rounded-full bg-surface-2 p-1">
        {(["normal", "private"] as const).map((v) => (
          <button key={v} role="tab" aria-selected={view === v} onClick={() => { setEvents(null); setView(v) }}
                  className={cn("h-9 rounded-full px-4 text-sm font-medium", view === v ? "bg-white shadow-(--shadow-card)" : "text-ink-2")}>
            {v === "normal" ? "All activity" : "Private (incognito)"}
          </button>
        ))}
      </div>
      {events === null ? (
        <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-16 w-full rounded-card" />)}</div>
      ) : events.length === 0 ? (
        <EmptyState art="orders" title={view === "normal" ? "Nothing yet" : "No private activity"} headingLevel={3}>
          {view === "normal" ? "Searches, cart changes and orders by you, Genie or a connected app appear here."
                             : "Orders placed in incognito are listed only here, never in your history or Genie's memory."}
        </EmptyState>
      ) : (
        <ol className="space-y-2" aria-label="Activity, newest first">
          {(raw ? events.map((e) => ({ e, count: 1 })) : grouped(events)).map(({ e, count }) => {
            const who = WHO[e.actor] ?? { label: e.actor, icon: Globe }
            const blocked = e.outcome !== "ok"
            const line = raw ? argsLine(e.args_summary) : typeof e.args_summary.query === "string" ? `\u201c${e.args_summary.query}\u201d` : ""
            const what = !raw && e.tool === "injection_shield"
              ? count > 1 ? `Ignored instructions hidden in ${count} restaurant descriptions` : "Ignored instructions hidden in a restaurant description"
              : raw ? e.tool : plain(e.tool)
            return (
              <li key={e.id} className="flex gap-fib2 rounded-card bg-white p-fib2 shadow-(--shadow-card)">
                <span className={cn("grid size-9 shrink-0 place-items-center rounded-full", blocked ? "bg-nonveg/10 text-nonveg" : "bg-surface text-ink")} aria-hidden>
                  {blocked ? <ShieldX className="size-4" /> : <who.icon className="size-4" />}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="type-subhead">
                    <span className="font-semibold">{who.label}</span> · {raw ? <code className="text-[13px]">{what}</code> : what}
                    {blocked && !(e.tool === "injection_shield" && !raw) && <span className="font-semibold text-nonveg"> · {e.outcome === "blocked" ? "blocked" : "not done"}</span>}
                  </p>
                  {blocked && e.blocked_reason && e.tool !== "injection_shield" && <p className="type-caption text-ink">{raw ? e.blocked_reason : reasonText(e.blocked_reason)}</p>}
                  {raw && e.tool === "injection_shield" && e.blocked_reason && <p className="type-caption text-ink">{e.blocked_reason}</p>}
                  {line && <p className="truncate type-caption text-ink-2">{line}</p>}
                  <p className="type-caption text-ink-2">
                    <time dateTime={e.created_at} className="num">{new Date(e.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}</time>
                    {raw && e.confirmation_id && <> · confirmation <span className="num">{e.confirmation_id}</span></>}
                    {e.order_id && <> · <Link href={`/orders/${e.order_id}`} className="font-medium text-accent-700 underline-offset-4 hover:underline">{e.order_id}</Link></>}
                  </p>
                </div>
              </li>
            )
          })}
        </ol>
      )}
    </div>
  )
}

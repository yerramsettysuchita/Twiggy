"use client"
/**
 * Assistant permissions (Phase 4.5 B5): every key that can act on this account, from GET /api/me/tokens.
 *   - Connected apps (kind "mcp" or "eval"): name, scopes in plain words, its own last action and time (each audit
 *     event records the token that acted), expiry, and one-tap revoke (DELETE /api/me/tokens/{id}).
 *   - Genie: one line, because each chat turn gets its own short key that the server revokes after the turn.
 *   - "Connect an app": POST /api/me/tokens with the scopes the user ticks. The key is shown once, here only; the
 *     server stores its hash, and a security notification is sent (it links back to this page).
 * Revoking is enforced by the server on every request (deps.py and mcp_server.py reject a revoked key).
 */
import { useEffect, useId, useState } from "react"
import { Bot, Copy, KeyRound, PlugZap, Plus, ShieldCheck } from "lucide-react"
import { Button } from "@/components/ds/button"
import { EmptyState } from "@/components/ds/empty-state"
import { Field, FormNote, TextInput } from "@/components/ds/field"
import { Pill } from "@/components/ds/pill"
import { Skeleton } from "@/components/ds/skeleton"
import { API_URL, api, errorOf, type Schemas } from "@/lib/api/client"

type Token = Schemas["TokenInfo"]
type Scope = "read" | "order"

const SCOPE_WORDS: Record<string, string> = {
  read: "Search, menus, cart and order status",
  order: "Change the cart, preview, place and cancel orders",
}
const ACTION_WORDS: Record<string, string> = {
  search_restaurants: "searched restaurants", get_menu: "opened a menu", view_cart: "looked at the cart",
  add_to_cart: "added to the cart", update_cart_item: "changed the cart", preview_order: "previewed an order",
  place_order: "placed an order", cancel_order: "cancelled an order", track_order: "checked an order",
  connect_client: "connected", report_issue: "reported a problem",
}
const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })

function lastAction(t: Token): string {
  if (!t.last_action) return t.last_used_at ? `Last used ${when(t.last_used_at)}` : "Not used yet"
  const [, tool, outcome] = /^(\S+)(?: \((\w+)\))?/.exec(t.last_action) ?? [, t.last_action, ""]
  const words = ACTION_WORDS[tool] ?? tool.replaceAll("_", " ")
  const blocked = outcome && outcome !== "ok" ? " (blocked)" : ""
  return `Last: ${words}${blocked}${t.last_action_at ? `, ${when(t.last_action_at)}` : ""}`
}

export function Assistants() {
  const [tokens, setTokens] = useState<Token[] | null>(null)
  const [now, setNow] = useState(0)  // when the list was read: expiry is judged against that moment
  const [error, setError] = useState<string | null>(null)
  const load = () => api.GET("/api/me/tokens").then(({ data }) => { setNow(Date.now()); setTokens(data ?? []) })
  useEffect(() => { void load() }, [])

  async function revoke(t: Token) {
    setError(null)
    const { error: e } = await api.DELETE("/api/me/tokens/{token_id}", { params: { path: { token_id: t.id } } })
    if (e) setError(errorOf(e).message)
    await load()
  }

  if (tokens === null) return <div className="space-y-2">{[0, 1].map((i) => <Skeleton key={i} className="h-20 w-full rounded-card" />)}</div>
  const apps = tokens.filter((t) => (t.kind === "mcp" || t.kind === "eval") && !t.revoked && Date.parse(t.expires_at) > now)
  const genie = tokens.filter((t) => t.kind === "genie")
  const genieLive = genie.filter((t) => !t.revoked && Date.parse(t.expires_at) > now).length

  return (
    <div className="space-y-fib3">
      {error && <FormNote tone="error">{error}</FormNote>}
      {apps.length === 0 ? (
        <EmptyState art="orders" title="No connected apps" headingLevel={3}>
          Apps like Claude Desktop or Cursor can order for you through Twiggy&rsquo;s MCP server. Connect one below; you choose what it may do.
        </EmptyState>
      ) : (
        <ul className="space-y-fib1" aria-label="Connected apps">
          {apps.map((t) => (
            <li key={t.id} className="flex flex-wrap items-start gap-fib2 rounded-card bg-white p-fib3 shadow-(--shadow-card)">
              <PlugZap className="mt-0.5 size-5 shrink-0 text-accent-600" aria-hidden />
              <div className="min-w-0 flex-1 space-y-1">
                <p className="type-headline">{t.client_name || (t.kind === "eval" ? "Test key" : "MCP app")}</p>
                <div className="flex flex-wrap gap-1.5">
                  {t.scopes.map((s) => <Pill key={s} size="sm" tone={s === "order" ? "accent" : "neutral"}>{s === "order" ? "Can order" : "Can read"}</Pill>)}
                </div>
                <p className="type-caption text-ink-2">{t.scopes.map((s) => SCOPE_WORDS[s] ?? s).join(". ")}.</p>
                <p className="type-caption text-ink-2 tabular-nums">{lastAction(t)} · expires {when(t.expires_at)}</p>
              </div>
              <Button variant="secondary" className="h-11" onClick={() => void revoke(t)}>
                Revoke<span className="sr-only"> {t.client_name || "this app"}</span>
              </Button>
            </li>
          ))}
        </ul>
      )}

      <div className="flex items-start gap-fib2 rounded-card bg-surface p-fib3">
        <Bot className="mt-0.5 size-5 shrink-0 text-accent-600" aria-hidden />
        <p className="type-subhead text-ink-2">
          <span className="font-semibold text-ink">Genie</span> gets a fresh key for each message and the server revokes it when the reply ends.
          {" "}{genie.length === 0 ? "No Genie turns yet." : `${genie.length} turn${genie.length === 1 ? "" : "s"} so far, ${genieLive} key${genieLive === 1 ? "" : "s"} live right now.`}
        </p>
      </div>

      <ConnectApp onDone={() => void load()} />
    </div>
  )
}

function ConnectApp({ onDone }: { onDone: () => void }) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const [name, setName] = useState("")
  const [scopes, setScopes] = useState<Scope[]>(["read"])
  const [key, setKey] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)

  async function connect() {
    setBusy(true); setError(null)
    const { data, error: e } = await api.POST("/api/me/tokens", { body: { client_name: name.trim(), scopes } })
    setBusy(false)
    if (e || !data) { setError(errorOf(e).message); return }
    setKey(data.token); onDone()
  }
  const toggle = (s: Scope) => setScopes((v) => v.includes(s) ? v.filter((x) => x !== s) : [...v, s])

  if (!open) return <Button variant="secondary" onClick={() => setOpen(true)}><Plus aria-hidden />Connect an app</Button>

  if (key) return (
    <div className="space-y-fib2 rounded-card bg-white p-fib3 shadow-(--shadow-card)">
      <p className="flex items-center gap-2 type-headline"><KeyRound className="size-5 text-accent-600" aria-hidden />Your key for {name.trim()}</p>
      <p className="type-subhead text-ink-2">Shown once. Twiggy keeps only a hash, so copy it now. Use it as the Bearer token for <code className="break-all">{API_URL}/mcp</code>.</p>
      <code data-testid="new-key" className="block break-all rounded-[14px] bg-surface px-4 py-3 text-sm">{key}</code>
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" onClick={() => { void navigator.clipboard?.writeText(key).then(() => setCopied(true)) }}>
          <Copy aria-hidden />{copied ? "Copied" : "Copy key"}
        </Button>
        <Button variant="tertiary" onClick={() => { setKey(null); setOpen(false); setName(""); setScopes(["read"]); setCopied(false) }}>Done</Button>
      </div>
      <p role="status" className="type-caption text-ink-2">A security notification was sent to you, with a link here to revoke it.</p>
    </div>
  )

  return (
    <form className="space-y-fib2 rounded-card bg-white p-fib3 shadow-(--shadow-card)" onSubmit={(e) => { e.preventDefault(); void connect() }}>
      <Field id={`${id}-name`} label="App name" hint="So you can tell your keys apart, for example Claude Desktop.">
        <TextInput id={`${id}-name`} value={name} maxLength={60} onChange={(e) => setName(e.target.value)} aria-describedby={`${id}-name-hint`} />
      </Field>
      <fieldset className="space-y-2">
        <legend className="type-subhead font-semibold">What it may do</legend>
        {(["read", "order"] as const).map((s) => (
          <label key={s} className="flex min-h-11 items-start gap-3">
            <input type="checkbox" checked={scopes.includes(s)} onChange={() => toggle(s)} className="mt-1 size-5 accent-accent-600" />
            <span><span className="font-medium">{s === "read" ? "Read" : "Order"}</span><span className="block type-caption text-ink-2">{SCOPE_WORDS[s]}</span></span>
          </label>
        ))}
      </fieldset>
      <p className="flex items-start gap-2 type-caption text-ink-2">
        <ShieldCheck className="mt-0.5 size-4 shrink-0 text-veg" aria-hidden />
        Either way it cannot change your address or food passport, or get past the allergen and diet checks. Every order needs a fresh preview first, and orders above ₹2,000 or your budget need an explicit high-value confirmation.
      </p>
      {error && <FormNote tone="error">{error}</FormNote>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" loading={busy} disabled={!name.trim() || scopes.length === 0}>Create key</Button>
        <Button type="button" variant="tertiary" onClick={() => setOpen(false)}>Cancel</Button>
      </div>
    </form>
  )
}

"use client"
/**
 * Notifications in the app: the unread count for the header bell, the settings card on the profile
 * (tone, email for essentials, one-tap unsubscribe per promo type, web push) and the push prompt that is asked once.
 * Every rule (quiet hours, daily cap, essentials always) is decided on the server in notifications/rules.py;
 * this file only shows and changes the user's choices.
 */
import { useCallback, useEffect, useState } from "react"
import { usePathname } from "next/navigation"
import { BellRing } from "lucide-react"
import { Button, Spinner } from "@/components/ds/button"
import { InfoToggle } from "@/components/ds/info-toggle"
import { Chip } from "@/components/ds/chip"
import { switchStyles } from "@/components/ds/field"
import { api, errorOf } from "@/lib/api/client"

type Prefs = { tone: "playful" | "simple" | "off"; quiet_start: string; quiet_end: string; promo_daily_cap: number
  type_toggles: Record<string, boolean>; channels: string[]; push_prompt: "accepted" | "declined" | null; ask_push: boolean }

/** Promo types the user can switch off one by one (essentials cannot be switched off: they are about their order). */
const PROMOS: { type: string; label: string }[] = [
  { type: "fair_price_alert", label: "Fair price alerts on dishes you like" },
  { type: "rain_heads_up", label: "Rain heads up (longer delivery times)" },
  { type: "budget_nudge", label: "Budget nudges near your daily cap" },
  { type: "group_order_activity", label: "Group order activity" },
  { type: "weekly_summary", label: "Weekly honest summary" },
]

/** Unread in-app notifications; refreshed on every page change (reading also catches up on order status). */
export function useUnread() {
  const path = usePathname()
  const [n, setN] = useState(0)
  useEffect(() => {
    let live = true
    void api.GET("/api/notifications", { params: { query: { limit: 30 } } }).then(({ data }) => {
      if (live && data) setN((data as { unread: number }).unread)
    })
    return () => { live = false }
  }, [path])
  return n
}

function b64ToBytes(b64: string): Uint8Array<ArrayBuffer> {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4)
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"))
  const out = new Uint8Array(new ArrayBuffer(raw.length))
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i)
  return out
}

/** Browser push on this device: the browser's own permission question, then the subscription stored on our server. */
async function subscribePush(publicKey: string | null | undefined) {
  if (!publicKey) throw new Error("Push is not configured on this server.")
  const reg = await navigator.serviceWorker?.getRegistration()
  if (!reg) throw new Error("Push works in the installed app or the production site (no service worker here).")
  if ((await Notification.requestPermission()) !== "granted")
    throw new Error("Notifications are blocked in this browser. You can allow them in the browser's site settings.")
  const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(publicKey) })
  const { error } = await api.POST("/api/push/subscribe", { body: sub.toJSON() as never })
  if (error) throw new Error(errorOf(error).message)
}

/**
 * Ask once, never spam: after an order is placed (a moment when updates help), and only if the server says this
 * account was never asked (ask_push) and push works here. Our own question comes first; the browser's permission
 * prompt appears only after "Turn on". Either answer is stored on the server, so it is never asked again on any
 * visit or device; the profile's notification settings change it later.
 */
export function PushPrompt() {
  const [show, setShow] = useState(false)
  const [key, setKey] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)

  useEffect(() => {
    let live = true
    void Promise.all([api.GET("/api/me/notification-prefs"), api.GET("/api/push/key")]).then(([p, k]) => {
      if (!live) return
      const prefs = p.data as Prefs | undefined
      const push = k.data as { enabled: boolean; public_key: string | null } | undefined
      setKey(push?.public_key ?? null)
      setShow(!!prefs?.ask_push && !!push?.enabled && typeof Notification !== "undefined")
    })
    return () => { live = false }
  }, [])

  async function answer(a: "accepted" | "declined") {
    setBusy(true)
    await api.POST("/api/me/push-prompt", { body: { answer: a } })
    if (a === "declined") return setShow(false)
    try {
      await subscribePush(key)
      setShow(false)
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Could not turn on notifications.")
    }
    setBusy(false)
  }

  if (!show) return null
  return (
    // floating above the page (and the phone's bottom navigation), so appearing late never shifts the order page
    <section aria-labelledby="push-ask"
             className="fixed inset-x-0 bottom-[calc(84px+env(safe-area-inset-bottom))] z-50 mx-auto flex w-[min(440px,calc(100vw-26px))] flex-col gap-fib2 rounded-card bg-white p-fib3 shadow-float md:bottom-6 md:left-auto md:right-6 md:mx-0">
      <div className="flex items-start gap-fib2">
        <span className="grid size-11 shrink-0 place-items-center rounded-full bg-accent-50 text-accent-700" aria-hidden><BellRing className="size-5" /></span>
        <div className="min-w-0 flex-1">
          <h2 id="push-ask" className="type-headline">Get order updates on this device?</h2>
          <p className="type-subhead text-ink-2">
            {msg ?? "Only order updates and safety alerts, plus anything you turn on in your profile. We ask once."}
          </p>
        </div>
      </div>
      {msg ? (
        <Button variant="secondary" onClick={() => setShow(false)}>OK</Button>
      ) : (
        <div className="flex shrink-0 justify-end gap-2">
          <Button variant="ghost" disabled={busy} onClick={() => answer("declined")}>Not now</Button>
          <Button loading={busy} onClick={() => answer("accepted")}>Turn on</Button>
        </div>
      )}
    </section>
  )
}

export function NotificationSettings() {
  const [prefs, setPrefs] = useState<Prefs | null>(null)
  const [push, setPush] = useState<{ enabled: boolean; public_key: string | null } | null>(null)
  const [msg, setMsg] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    void api.GET("/api/me/notification-prefs").then(({ data }) => setPrefs(data as Prefs))
    void api.GET("/api/push/key").then(({ data }) => setPush(data as { enabled: boolean; public_key: string | null }))
  }, [])

  /** Shows the change at once, then saves; the server's answer (or the old value on an error) wins. */
  const save = useCallback(async (patch: Record<string, unknown>) => {
    let before: Prefs | null = null
    setPrefs((p) => {
      before = p
      if (!p) return p
      const next = { ...p, type_toggles: { ...p.type_toggles, ...((patch.type_toggles as Record<string, boolean>) ?? {}) } }
      if (patch.tone) next.tone = patch.tone as Prefs["tone"]
      if (patch.email_essentials !== undefined)
        next.channels = patch.email_essentials ? [...new Set([...p.channels, "email"])] : p.channels.filter((c) => c !== "email")
      return next
    })
    const { data, error } = await api.PATCH("/api/me/notification-prefs", { body: patch as never })
    if (data) setPrefs(data as Prefs)
    else {
      setPrefs(before)
      setMsg(errorOf(error).message)
    }
  }, [])

  async function togglePush(on: boolean) {
    setBusy(true)
    setMsg(null)
    try {
      if (!on) {
        const reg = await navigator.serviceWorker?.getRegistration()
        await (await reg?.pushManager.getSubscription())?.unsubscribe()
        await api.DELETE("/api/push/subscribe")
      } else {
        await subscribePush(push?.public_key)
      }
      // the remembered answer to the push question follows this switch (the after-order prompt never returns)
      await api.PATCH("/api/me/notification-prefs", { body: { push_prompt: on ? "accepted" : "declined" } })
      const { data } = await api.GET("/api/me/notification-prefs")
      setPrefs(data as Prefs)
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Could not change push notifications.")
    }
    setBusy(false)
  }

  if (!prefs) return null
  const pushOn = prefs.channels.includes("web_push")
  const tone = (t: Prefs["tone"], label: string) => (
    <Chip selected={prefs.tone === t} onClick={() => save({ tone: t })}>{label}</Chip>
  )
  const row = "flex min-h-13 cursor-pointer items-center justify-between gap-fib2 px-fib3 py-2 type-subhead"
  const group = "overflow-hidden rounded-card bg-white shadow-(--shadow-card)"
  const groupTitle = "px-fib3 pt-fib2 pb-1 type-caption font-semibold uppercase tracking-[0.06em] text-ink-2"
  return (
    <section aria-labelledby="notif" className="space-y-fib2">
      <div className="flex flex-wrap items-center gap-x-2">
        <h2 id="notif" className="flex min-h-11 flex-1 items-center gap-2 type-headline">
          <BellRing className="size-5 text-accent-600" aria-hidden />Notifications
        </h2>
        <InfoToggle label="How notifications work">
          <p className="mb-fib1 rounded-[14px] bg-surface p-fib2 type-caption text-ink-2">
            Order updates and safety alerts always reach you in the app. Everything else respects quiet hours
            ({prefs.quiet_start} to {prefs.quiet_end}), at most {prefs.promo_daily_cap} a day, and the switches below. Each
            notification says why you got it.
          </p>
        </InfoToggle>
        <p className="basis-full -mt-1 type-subhead text-ink-2">Order and safety updates always reach you.</p>
      </div>
      <fieldset className={group}>
        <legend className="sr-only">Tone</legend>
        <p aria-hidden className={groupTitle}>Tone</p>
        <div className="flex flex-wrap gap-2 px-fib3 pt-1 pb-fib2">{tone("playful", "Playful")}{tone("simple", "Simple")}{tone("off", "Essentials only")}</div>
      </fieldset>
      <fieldset className={group}>
        <legend className="sr-only">Suggestions</legend>
        <p aria-hidden className={groupTitle}>Suggestions</p>
        <div className="divide-y divide-hairline">
          {PROMOS.map((p) => {
            const on = prefs.type_toggles[p.type] !== false && prefs.tone !== "off"
            return (
              <label key={p.type} className={row}>
                {p.label}
                <input type="checkbox" className={switchStyles} checked={on} disabled={prefs.tone === "off"}
                       onChange={(e) => save({ type_toggles: { [p.type]: e.target.checked } })} />
              </label>
            )
          })}
        </div>
      </fieldset>
      <fieldset className={group}>
        <legend className="sr-only">Channels</legend>
        <p aria-hidden className={groupTitle}>Channels</p>
        <div className="divide-y divide-hairline">
          <label className={row}>
            Also email order updates and safety alerts (no promotions)
            <input type="checkbox" className={switchStyles} checked={prefs.channels.includes("email")}
                   onChange={(e) => save({ email_essentials: e.target.checked })} />
          </label>
          <label className={row}>
            <span className="flex items-center gap-2">
              Push notifications on this device{!push?.enabled && " (not set up on this server)"}
              {busy && <Spinner className="size-4" />}
            </span>
            <input type="checkbox" className={switchStyles} checked={pushOn} disabled={busy || !push?.enabled}
                   onChange={(e) => togglePush(e.target.checked)} />
          </label>
        </div>
      </fieldset>
      {msg && <p role="status" className="rounded-[14px] bg-warning-tint px-fib2 py-2 type-subhead text-ink">{msg}</p>}
    </section>
  )
}

"use client"
/**
 * D5 rain mode (backend/app/services/rain.py). Off: one quiet button, "Raining where you are?". On: a short, honest
 * note: delivery times include extra time so riders can ride safely, and there is never a rain fee. The longer times
 * come from the server (every ETA for this account), so search, menus, the cart, the bill and tracking all agree.
 * Live weather (when the server has it switched on) only OFFERS it: "Live weather says it is raining near you".
 * The user decides; "Not now" is remembered for this browser session. Their own report lasts 3 hours.
 */
import { useState, useSyncExternalStore } from "react"
import { CloudRain } from "lucide-react"
import { Button } from "@/components/ds/button"
import { api } from "@/lib/api/client"
import { useSession } from "@/lib/session"
import { cn } from "@/lib/utils"

const NOT_NOW = "twiggy-rain-offer-not-now"
function subscribe(cb: () => void) {
  window.addEventListener(NOT_NOW, cb)
  return () => window.removeEventListener(NOT_NOW, cb)
}

export function RainMode({ className }: { className?: string }) {
  const { profile, refresh } = useSession()
  const [busy, setBusy] = useState(false)
  const dismissed = useSyncExternalStore(subscribe, () => sessionStorage.getItem(NOT_NOW) === "1", () => false)
  if (!profile || profile.is_eval) return null
  const rain = profile.rain

  async function report(raining: boolean) {
    setBusy(true)
    await api.PUT("/api/me/rain", { body: { raining } })
    await refresh()
    setBusy(false)
  }

  if (!rain?.on && rain?.offer && !dismissed) {
    return (
      <div role="status" className={cn("flex flex-wrap items-center gap-x-fib2 gap-y-2 rounded-[16px] bg-[#E8EEF6] px-fib2 py-3", className)}>
        <CloudRain className="size-5 shrink-0 text-[#2F4A6B]" aria-hidden />
        <p className="min-w-0 flex-1 basis-[16rem] type-subhead text-ink">
          <span className="font-semibold">Live weather says it is raining near you.</span> Turn on rain mode? Delivery
          times get extra time so riders can ride safely. No rain fee, ever.
        </p>
        <div className="flex gap-2">
          <Button variant="secondary" loading={busy} onClick={() => void report(true)}>Turn on</Button>
          <Button variant="ghost" onClick={() => { sessionStorage.setItem(NOT_NOW, "1"); window.dispatchEvent(new Event(NOT_NOW)) }}>Not now</Button>
        </div>
      </div>
    )
  }
  if (!rain?.on) {
    return (
      <button type="button" onClick={() => void report(true)} disabled={busy}
              className={cn("inline-flex min-h-11 items-center gap-2 rounded-full px-1 text-[15px] font-medium text-ink-2 hover:text-ink disabled:opacity-60", className)}>
        <CloudRain className="size-4" aria-hidden />Raining where you are? <span className="font-semibold text-accent-700">Turn on rain mode</span>
      </button>
    )
  }
  const until = rain.until ? new Date(rain.until).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" }) : null
  return (
    <div role="status" className={cn("flex flex-wrap items-center gap-x-fib2 gap-y-2 rounded-[16px] bg-[#E8EEF6] px-fib2 py-3", className)}>
      <CloudRain className="size-5 shrink-0 text-[#2F4A6B]" aria-hidden />
      <p className="min-w-0 flex-1 basis-[16rem] type-subhead text-ink">
        <span className="font-semibold">Rain mode is on.</span> Delivery times include extra time so riders can ride safely.
        No rain fee, ever.
        <span className="block type-caption text-ink-2">
          {until ? `You said it is raining. On until ${until}.` : ""}
        </span>
      </p>
      <Button variant="secondary" loading={busy} onClick={() => void report(false)}>Turn off</Button>
    </div>
  )
}

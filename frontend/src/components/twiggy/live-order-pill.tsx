"use client"
/**
 * Batch G "live order pill": while an order is on its way, a small pill above the bottom navigation (and above the
 * cart bar) says where it is and how long is left, and opens its tracking page. The status and minutes are the
 * server's own (GET /api/orders, the same computed-on-read status as tracking); refreshed every 30 s while the tab
 * is visible, and at once after an order is placed. Hidden on that order's own page. Incognito orders are not
 * listed by GET /api/orders, so they never show here either.
 */
import { useCallback, useEffect, useState } from "react"
import Link from "next/link"
import { usePathname } from "next/navigation"
import { Bike, ChevronRight } from "lucide-react"
import { api, type Order } from "@/lib/api/client"
import { useSession } from "@/lib/session"

const SAY: Record<string, string> = {
  PLACED: "Order placed", ACCEPTED: "Restaurant accepted your order", PREPARING: "Your food is being prepared",
  OUT_FOR_DELIVERY: "Your order is on the way",
}

export function useLiveOrder(): Order | null {
  const { profile } = useSession()
  const [live, setLive] = useState<Order | null>(null)
  const load = useCallback(async () => {
    if (!profile) return setLive(null)
    const { data } = await api.GET("/api/orders")
    setLive((data ?? []).find((o) => o.status in SAY) ?? null)
  }, [profile])
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the first read, then every 30 s while visible
    void load()
    const tick = window.setInterval(() => { if (document.visibilityState === "visible") void load() }, 30_000)
    const placed = () => void load()
    window.addEventListener("twiggy:order-placed", placed)
    return () => { window.clearInterval(tick); window.removeEventListener("twiggy:order-placed", placed) }
  }, [load])
  return live
}

export function LiveOrderPill({ order }: { order: Order }) {
  const path = usePathname()
  if (path?.startsWith(`/orders/${order.order_id}`)) return null
  return (
    <Link href={`/orders/${order.order_id}`}
          className="pointer-events-auto flex min-h-11 w-full items-center gap-2.5 rounded-full bg-ink py-2 pl-3 pr-4 text-white shadow-(--shadow-float) hover:bg-black">
      <span className="grid size-8 shrink-0 place-items-center rounded-full bg-white/15"><Bike className="size-4" aria-hidden /></span>
      <span className="min-w-0 flex-1 truncate text-[15px] font-semibold">
        {SAY[order.status]}
        <span className="font-normal text-white/80"> · {order.restaurant_name}{order.eta ? ` · ${order.eta.label}` : ""}</span>
      </span>
      <span className="flex shrink-0 items-center gap-0.5 text-sm font-semibold">Track<ChevronRight className="size-4" aria-hidden /></span>
    </Link>
  )
}

"use client"
/**
 * Live tracking: GET /api/orders/{id} once, then the SSE stream /api/orders/{id}/stream pushes an `update` (the
 * whole order) whenever the status, the sub-stage, the rider's position or the ETA changes, and `end` when it is
 * delivered or cancelled. The status is computed on the server from placed_at, so a reload shows the same truth.
 * EventSource cannot send an Authorization header, so the stream is read with fetch.
 * The rider is fictional (invented name, initials avatar). The 4 digit handover code is shown only here, to the
 * order's owner; the API never gives it to Genie or MCP clients.
 */
import { use, useEffect, useState } from "react"
import { preconnect } from "react-dom"
import Link from "next/link"
import dynamic from "next/dynamic"
import { ArrowLeft, Bike, Check, FileText, KeyRound, MapPin, Phone, Star, XCircle } from "lucide-react"
import { Button } from "@/components/ds/button"
import { Card } from "@/components/ds/card"
import { EmptyState } from "@/components/ds/empty-state"
import { Skeleton } from "@/components/ds/skeleton"
import { API_URL, api, errorOf, getToken, type Order } from "@/lib/api/client"
import { cn, inr, maskPhone, rupees } from "@/lib/utils"
import { BillTable } from "@/components/twiggy/cart-sheet"
import { PushPrompt } from "@/components/twiggy/notify-bits"
import { AllergyCard } from "@/components/twiggy/allergy-card"
import { ExplainBill } from "@/components/twiggy/explain-bill"
import { OrderReplay } from "@/components/twiggy/order-replay"
import { RateOrder, ReorderButton } from "@/components/twiggy/order-after"
import { FeedbackTriage, ReportIssue } from "@/components/twiggy/report-issue"
import { RouteSketch } from "@/components/twiggy/route-sketch"
import { takeOrder } from "@/lib/order-prefetch"

const loadMap = () => import("@/components/twiggy/track-map")
// The route sketch paints at once from the order data; the Leaflet map loads behind it and fades in over it
// once its tiles are in (see route-sketch.tsx), so nothing needs a loading placeholder.
const TrackMap = dynamic(() => loadMap().then((m) => m.TrackMap), { ssr: false, loading: () => null })

type Point = { lat: number; lng: number }  // restaurant_location and home_location are {lat, lng} dicts in the API
type Rider = { name: string; initials: string; vehicle: string; rating: number; contact: string }
const STEPS: Record<string, string> = {
  PLACED: "Placed", ACCEPTED: "Accepted", PREPARING: "Preparing", OUT_FOR_DELIVERY: "On the way", DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
}

export default function OrderPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const [order, setOrder] = useState<Order | null>(null)
  const [missing, setMissing] = useState(false)
  const [live, setLive] = useState<"connecting" | "live" | "ended" | "offline">("connecting")
  const [note, setNote] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [mapReady, setMapReady] = useState(false)

  // The route sketch (drawn from the order) is the first paint. The live map is mounted only after the sketch is on
  // screen (mapWanted), so its code and stylesheet never hold up that first paint, and the live stream opens once
  // the first copy of the order has arrived. Opening the tile server connection early costs nothing.
  preconnect("https://tile.openstreetmap.org")
  const [mapWanted, setMapWanted] = useState(false)
  useEffect(() => {
    if (!order || mapWanted) return
    let t = 0
    const raf = requestAnimationFrame(() => { t = window.setTimeout(() => setMapWanted(true), 0) }) // after the paint
    return () => {
      cancelAnimationFrame(raf)
      clearTimeout(t)
    }
  }, [order, mapWanted])

  useEffect(() => {
    let stop = false
    const ctrl = new AbortController()
    const first = takeOrder(id).then(({ data }) => { // started by the app shell already (lib/order-prefetch.ts)
      if (stop) return
      if (data) setOrder(data)
      else setMissing(true)
    })
    void (async () => {
      try {
        await first
        const res = await fetch(`${API_URL}/api/orders/${encodeURIComponent(id)}/stream?interval=2`, {
          headers: { Authorization: `Bearer ${getToken() ?? ""}`, Accept: "text/event-stream" },
          signal: ctrl.signal,
        })
        if (!res.ok || !res.body) return setLive("offline")
        setLive("live")
        const reader = res.body.getReader()
        const dec = new TextDecoder()
        let buf = ""
        for (;;) {
          const { value, done } = await reader.read()
          if (done) break
          buf += dec.decode(value, { stream: true })
          let cut
          while ((cut = buf.indexOf("\n\n")) >= 0) {
            const block = buf.slice(0, cut)
            buf = buf.slice(cut + 2)
            const event = /^event: (.+)$/m.exec(block)?.[1]
            const data = /^data: (.+)$/m.exec(block)?.[1]
            if (!event || !data) continue
            const payload = JSON.parse(data)
            if (event === "update" && payload.order && !stop) setOrder(payload.order as Order)
            if (event === "end" && !stop) setLive("ended")
          }
        }
        if (!stop) setLive((s) => (s === "live" ? "ended" : s))
      } catch {
        if (!stop) setLive("offline")
      }
    })()
    return () => {
      stop = true
      ctrl.abort()
    }
  }, [id])

  /** The invoice needs the bearer token, so it is fetched and opened as a blob, not linked. */
  async function openInvoice() {
    const res = await fetch(`${API_URL}/api/orders/${encodeURIComponent(id)}/invoice.pdf`, {
      headers: { Authorization: `Bearer ${getToken() ?? ""}` },
    })
    if (!res.ok) return setNote("Could not load the invoice. Try again.")
    window.open(URL.createObjectURL(await res.blob()), "_blank", "noopener")
  }

  async function cancel() {
    setBusy(true)
    const { data, error } = await api.POST("/api/orders/{order_id}/cancel", { params: { path: { order_id: id } } })
    setBusy(false)
    if (error) return setNote(errorOf(error).message)
    setNote(`Cancelled. Refund ${rupees(data.refund_amount ?? 0)}: ${(data.refund_status ?? "").replaceAll("_", " ").toLowerCase()}.`)
    const fresh = await api.GET("/api/orders/{order_id}", { params: { path: { order_id: id } } })
    if (fresh.data) setOrder(fresh.data)
  }

  if (missing) {
    return (
      <div className="page max-w-xl py-fib5">
        <EmptyState art="orders" title="Order not found" headingLevel={2}
                    action={<Button variant="secondary" nativeButton={false} render={<Link href="/profile" />}>Your orders</Button>}>
          It may belong to another account on this device.
        </EmptyState>
      </div>
    )
  }
  if (!order) {
    return (
      <div className="page max-w-3xl space-y-fib3 py-fib4" aria-busy="true">
        <Skeleton className="h-10 w-1/2" />
        <Skeleton className="aspect-[4/3] w-full rounded-card sm:aspect-[16/9]" />
      </div>
    )
  }

  const d = order.delivery
  const rider = (d?.rider ?? null) as Rider | null
  const mapProps = {
    route: d?.route ?? [], restaurant: order.restaurant_location as Point, home: order.home_location as Point,
    rider: order.status === "OUT_FOR_DELIVERY" || d?.stage === "AT_DOOR" ? order.rider : null,
    riderInitials: rider?.initials, delivered: order.status === "DELIVERED",
  }
  const done = order.status === "DELIVERED" || order.status === "CANCELLED"
  const steps = order.timeline.filter((t) => t.status !== "CANCELLED")
  const current = steps.filter((t) => t.done).at(-1)?.status

  return (
    <div className="page max-w-3xl space-y-fib3 py-fib3 md:py-fib4">
      <Link href="/profile" className="inline-flex min-h-11 items-center gap-1 rounded-full pr-3 type-subhead text-ink-2 hover:text-ink">
        <ArrowLeft className="size-4" aria-hidden />Your orders
      </Link>

      <header className="space-y-2">
        <p className="type-subhead text-ink-2">#{order.order_id} · {order.restaurant_name}</p>
        <h1 className="type-title" aria-live="polite">{d?.stage_label ?? STEPS[order.status]}</h1>
        <p className="num flex flex-wrap items-center gap-x-3 gap-y-1 type-body">
          {order.eta ? (order.eta.label.startsWith("arrives about ")  // a scheduled order before its kitchen starts
            ? <span>Scheduled: <strong className="font-semibold">{order.eta.label}</strong></span>
            : <span>Arriving in about <strong className="font-semibold">{order.eta.label}</strong></span>) :
            order.status === "DELIVERED" ? <span>{d?.on_time ? "Delivered on time." : inr(d?.delay_reason ?? "Delivered.")}</span> : null}
          <span className={cn("inline-flex h-7 items-center gap-1.5 rounded-full px-3 type-caption font-semibold",
                              live === "live" ? "bg-veg-tint text-veg" : "bg-surface text-ink-2")}>
            <span className={cn("size-2 rounded-full", live === "live" ? "animate-pulse bg-veg" : "bg-ink-2")} aria-hidden />
            {live === "live" ? "Live" : live === "connecting" ? "Connecting" : live === "ended" ? "Final" : "Updates paused, reload to retry"}
          </span>
        </p>
      </header>

      <PushPrompt />

      {order.status !== "CANCELLED" && order.restaurant_location && order.home_location && (
        <Card>
          <section aria-label="Delivery map">
            <div className="relative aspect-[4/3] w-full overflow-hidden bg-surface sm:aspect-[16/9]">
              <RouteSketch {...mapProps} label={mapReady ? "" : "Sketch of the delivery route from the restaurant to your address"} />
              {mapWanted && <TrackMap {...mapProps} onReady={() => setMapReady(true)} />}
              {d?.route_source === "straight_line" && (
                // said on the map itself, not only in the caption: this line is not a road
                <span className="absolute left-3 top-3 z-[500] rounded-full bg-white/95 px-3 py-1 type-caption font-medium text-ink shadow-(--shadow-card)">
                  Approximate route
                </span>
              )}
            </div>
            {d?.route_label && <p className="px-fib2 py-2.5 type-caption text-ink-2">{d.route_label}</p>}
          </section>
        </Card>
      )}

      {(d?.otp || rider) && (
        <div className="grid gap-fib2 sm:grid-cols-2">
          {d?.otp && (
            <section aria-label="Handover code" className="rounded-card bg-ink p-fib3 text-white shadow-(--shadow-card)">
              <p className="flex items-center gap-1.5 type-subhead font-semibold"><KeyRound className="size-4" aria-hidden />Handover code</p>
              <p className="num mt-1 text-[2.5rem] font-semibold leading-none tracking-[0.3em]">{d.otp}</p>
              <p className="mt-2 type-caption text-white/70">Read it out to the rider at your door. Only you can see it; Genie and MCP apps cannot.</p>
            </section>
          )}
          {rider && (
            <Card inset>
              <section aria-label="Your rider" className="flex items-center gap-fib2">
                <span className="grid size-14 shrink-0 place-items-center rounded-full bg-accent-600 text-lg font-semibold text-white" aria-hidden>
                  {rider.initials}
                </span>
                <span className="min-w-0">
                  <span className="block type-headline">{rider.name}</span>
                  <span className="num flex items-center gap-1 type-subhead text-ink-2">
                    <Bike className="size-4" aria-hidden />{rider.vehicle}
                    <Star className="ml-1.5 size-4" aria-hidden />{rider.rating}
                  </span>
                  <span className="block type-caption text-ink-2">Fictional rider. {rider.contact}</span>
                </span>
              </section>
            </Card>
          )}
        </div>
      )}

      <Card inset>
        <h2 className="mb-fib2 type-headline">Progress</h2>
        <ol aria-label="Order progress" className="relative">
          {steps.map((t, i) => {
            const now = t.status === current && !done
            const at = t.done && t.at ? new Date(t.at) : null
            return (
              <li key={t.status} className="relative flex gap-fib2 pb-fib3 last:pb-0">
                {i < steps.length - 1 && (
                  <span aria-hidden className={cn("absolute top-8 left-[13px] h-[calc(100%-24px)] w-0.5 rounded-full",
                                                  steps[i + 1].done ? "bg-ink" : "bg-hairline")} />
                )}
                <span className={cn("relative grid size-7 shrink-0 place-items-center rounded-full transition-colors duration-(--duration-base)",
                                    t.done ? "bg-ink text-white" : "bg-white text-transparent ring-2 ring-hairline ring-inset",
                                    now && "ring-4 ring-accent-100")}>
                  <Check className="size-4" aria-hidden />
                </span>
                <span className="min-w-0 flex-1 pt-0.5">
                  <span className={cn("block type-subhead", t.done ? "font-semibold text-ink" : "text-ink-2")}>{STEPS[t.status]}</span>
                  {now && d?.stage_label && d.stage_label !== STEPS[t.status] && (
                    <span className="block type-caption text-accent-700">{d.stage_label}</span>
                  )}
                  <span className="sr-only">{t.done ? "done" : "not yet"}</span>
                </span>
                {at && !Number.isNaN(at.getTime()) && (
                  <time dateTime={t.at} className="pt-0.5 type-caption text-ink-2">
                    {at.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}
                  </time>
                )}
              </li>
            )
          })}
        </ol>
      </Card>

      <AllergyCard orderId={order.order_id} />

      <Card inset>
        <section aria-label="Delivery address" className="flex items-start gap-fib1 type-subhead">
          <MapPin className="mt-0.5 size-5 shrink-0 text-accent-600" aria-hidden />
          <span>
            {order.delivery_address}{d?.contactless ? " · contactless (left at the door)" : ""}
            {(d?.instructions?.length || d?.gate_note) ? (
              <span className="mt-1 block type-caption text-ink-2">
                For the rider: {[...(d?.instructions ?? []), ...(d?.gate_note ? [`“${d.gate_note}”`] : [])].join(" · ")}
              </span>
            ) : null}
            {order.contact_phone && (
              <span className="mt-1 flex items-center gap-1.5 type-caption text-ink-2">
                <Phone className="size-3.5" aria-hidden />The delivery partner calls <span className="num font-medium text-ink">{maskPhone(order.contact_phone)}</span>
              </span>
            )}
          </span>
        </section>
      </Card>

      <Card inset>
        <section aria-labelledby="bill" className="space-y-fib2">
          <h2 id="bill" className="type-headline">Bill</h2>
          <BillTable bill={order.bill} items={order.items} />
          {(order.item_notes?.length ?? 0) > 0 && (
            <ul className="space-y-0.5 type-caption text-ink-2" aria-label="Requests to the kitchen">
              {order.item_notes?.map((n) => (
                <li key={n.dish_id}>
                  <span className="font-medium text-ink">{n.name}</span>: {[n.spice_pref === "milder" ? "milder" : n.spice_pref === "spicier" ? "spicier" : null,
                    n.cooking_note ? `\u201c${n.cooking_note}\u201d` : null].filter(Boolean).join(" · ")}
                </li>
              ))}
            </ul>
          )}
          <ExplainBill orderId={order.order_id} />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="type-caption text-ink-2">
              {order.payment_method === "online"
                ? `Paid online through Razorpay (test mode)${order.payment_status && order.payment_status !== "paid" ? `, ${order.payment_status.replaceAll("_", " ")}` : ""}.`
                : "Pay on delivery."}
              {order.payment_reference && <span className="block">Payment id <span className="num font-semibold text-ink">{order.payment_reference}</span></span>}
              {order.payment_note && <span className="block">{order.payment_note}</span>}
            </p>
            <Button variant="tertiary" size="sm" onClick={() => void openInvoice()}>
              <FileText aria-hidden />Invoice (PDF)
            </Button>
          </div>
        </section>
      </Card>

      {note && <p role="status" className="rounded-[16px] bg-surface px-fib2 py-3 type-subhead">{note}</p>}
      {order.can_cancel && !done && (
        <Button variant="destructive" size="lg" block loading={busy} onClick={() => void cancel()}>
          <XCircle aria-hidden />Cancel order (full refund before pickup)
        </Button>
      )}
      {order.status === "DELIVERED" && <RateOrder order={order} onRated={setOrder} />}
      {(order.status === "DELIVERED" || order.status === "CANCELLED") && <ReorderButton orderId={order.order_id} />}
      {order.feedback_triage?.length ? <FeedbackTriage items={order.feedback_triage} /> : null}
      {order.status !== "CANCELLED" && <ReportIssue orderId={order.order_id} />}
      <OrderReplay orderId={order.order_id} />
      {order.status === "CANCELLED" && order.refund_amount != null && (
        <p className="type-subhead">Refund {rupees(order.refund_amount)}: {(order.refund_status ?? "").replaceAll("_", " ").toLowerCase()}.</p>
      )}
    </div>
  )
}

"use client"
/**
 * Cart: the bill on the cart itself, one "Place order and pay ₹X" tap that approves exactly that bill, then "Order
 * placed" and tracking. Used by the cart sheet and the /cart page.
 * Presentation only: every rule (one restaurant, diet and allergen re-check, the 2000 / budget / daily cap
 * re-confirm, the confirmation id) is decided on the server; this file shows it and sends the user's choices.
 */
import { useEffect, useRef, useState } from "react"
import Link from "next/link"
import { CalendarClock, CreditCard, EyeOff, Heart, Lock, MapPin, ShieldAlert, ShieldCheck, Wallet } from "lucide-react"
import { Button } from "@/components/ds/button"
import { Chip } from "@/components/ds/chip"
import { Sheet, SheetContent } from "@/components/ds/sheet"
import { Stepper } from "@/components/ds/stepper"
import { EmptyState } from "@/components/ds/empty-state"
import { TextInput } from "@/components/ds/field"
import { VegMark } from "@/components/ds/food"
import { api, errorOf, type Bill, type Order, type Preview } from "@/lib/api/client"
import { useCart } from "@/lib/cart"
import { useSession } from "@/lib/session"
import { cn, inr, rupees } from "@/lib/utils"
import { ExplainBill } from "./explain-bill"

function Line({ label, note, amount, strong }: { label: React.ReactNode; note?: React.ReactNode; amount: string; strong?: boolean }) {
  return (
    <tr>
      <td className="py-1 align-baseline">
        <span className="flex items-baseline">
          <span className={cn("min-w-0", strong && "font-semibold")}>{label}</span>
          <span aria-hidden className="leader" />
        </span>
        {note && <span className="block type-caption text-ink-2">{note}</span>}
      </td>
      <td className={cn("num whitespace-nowrap py-1 text-right align-baseline", strong && "font-semibold")}>{amount}</td>
    </tr>
  )
}

/**
 * The honest bill, printed as a receipt: food + one delivery fee + GST, nothing else. The fees other apps add are
 * listed under "Not charged" at ₹0, so the absence is visible, not just claimed. `compact` drops the GST split.
 */
export function BillTable({ bill, items, compact = false, className }: {
  bill: Bill; items?: { dish_id: string; name: string; quantity: number; line_total: number }[]; compact?: boolean; className?: string
}) {
  return (
    <div data-slot="receipt" className={cn("receipt-edge rounded-t-[16px] bg-surface px-fib2 pt-fib2 type-subhead", className)}>
      <table className="w-full border-collapse">
        <caption className="sr-only">Bill</caption>
        {items?.length ? (
          <tbody className="border-b border-dashed border-[#C7C7CC]">
            {items.map((i) => (
              <tr key={i.dish_id}>
                <td className="py-1 pb-1.5 align-baseline"><span className="num text-ink-2">{i.quantity} ×</span> {i.name}</td>
                <td className="num whitespace-nowrap py-1 pb-1.5 text-right align-baseline">{rupees(i.line_total)}</td>
              </tr>
            ))}
          </tbody>
        ) : null}
        <tbody>
          <Line label="Food" amount={rupees(bill.subtotal)} />
          <Line label="Delivery" note={compact ? undefined : inr(bill.delivery_fee_rule)} amount={rupees(bill.delivery_fee)} />
          <Line label="GST" note={compact ? undefined : `food ${rupees(bill.gst_food)} + delivery ${rupees(bill.gst_delivery)}`}
                amount={rupees(bill.gst_total)} />
        </tbody>
        <tbody className="border-t-2 border-ink">
          <tr>
            <td className="pt-fib1 type-headline">To pay</td>
            <td className="num pt-fib1 text-right text-[1.375rem] font-semibold tracking-tight">{rupees(bill.total)}</td>
          </tr>
        </tbody>
      </table>
      {bill.not_charged?.length ? (
        <div className="mt-fib2 rounded-[12px] bg-veg-tint px-3 py-2 text-veg">
          {compact ? (
            <p className="flex items-start gap-1.5 type-caption font-semibold"><ShieldCheck className="size-4 shrink-0" aria-hidden />Not charged: {bill.not_charged.join(", ")}.</p>
          ) : (
            <>
              <p className="flex items-center gap-1.5 type-caption font-semibold"><ShieldCheck className="size-4" aria-hidden />Not charged</p>
              <ul className="mt-1 grid max-w-sm grid-cols-2 gap-x-fib3 type-caption">
                {bill.not_charged.map((f) => (
                  <li key={f} className="flex justify-between gap-2"><span className="first-letter:uppercase">{f}</span><span className="num">₹0</span></li>
                ))}
              </ul>
            </>
          )}
        </div>
      ) : null}
    </div>
  )
}

type Slot = { at: string; label: string }
type PayConfig = { enabled: boolean; key_id: string | null; label: string }
type RazorpayResponse = { razorpay_order_id: string; razorpay_payment_id: string; razorpay_signature: string }
type RazorpayCheckout = { open(): void; on(event: string, cb: (e: { error?: { description?: string } }) => void): void }
declare global {
  interface Window { Razorpay?: new (options: Record<string, unknown>) => RazorpayCheckout }
}

/** Razorpay's Checkout script, loaded only when someone chooses to pay now (never on page load). */
function loadCheckout(): Promise<boolean> {
  if (window.Razorpay) return Promise.resolve(true)
  return new Promise((resolve) => {
    const s = document.createElement("script")
    s.src = "https://checkout.razorpay.com/v1/checkout.js"
    s.onload = () => resolve(true)
    s.onerror = () => resolve(false)
    document.body.appendChild(s)
  })
}

/** Server codes that void a preview (services/orders.py check_before_order): the user must approve the bill again. */
const PROMISE_BROKEN = new Set(["CART_CHANGED", "PRICE_CHANGED", "CONFIRMATION_EXPIRED"])

type Checkout = ReturnType<typeof useCheckout>
const INSTRUCTIONS = [
  { id: "leave_at_door", label: "Leave at the door" },
  { id: "avoid_calling", label: "Avoid calling" },
  { id: "no_bell", label: "Don't ring the bell" },
] as const
type InstructionId = (typeof INSTRUCTIONS)[number]["id"]

/**
 * The web checkout, Swiggy's shape: the cart shows the bill, and ONE button, "Place order and pay ₹X", is the
 * explicit approval of exactly that bill. The tap asks the server for a confirmation with expected_total = X (the
 * server refuses any other total: BILL_CHANGED, nothing placed), then places it, or takes the online payment first.
 * The confirmation id, the price promise and the 2000 / budget / daily cap re-confirm are unchanged server rules;
 * Genie (chat and MCP) keeps its own preview and "yes" exactly as before.
 */
export function useCheckout() {
  const { cart, setQty, refresh } = useCart()
  const { profile } = useSession()
  const [preview, setPreview] = useState<Preview | null>(null)  // reused while the bill and its id are still good
  const previewKey = useRef("") // what that preview was made for: any change (a kitchen note, a rider note) means a new one
  const [ack, setAck] = useState(false)
  const [order, setOrder] = useState<Order | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [pay, setPay] = useState<"cod" | "online">("cod")  // pay on delivery is the default, never pre-selected online
  const [incognito, setIncognito] = useState(false)  // kept out of history, "your usual" and Genie's memory
  const [notes, setNotes] = useState<InstructionId[]>([])
  const [gateNote, setGateNote] = useState("")
  const [payCfg, setPayCfg] = useState<PayConfig | null>(null)
  const [when, setWhen] = useState("")  // "" = deliver now; otherwise a slot (ISO) from the server's slot list
  const [slots, setSlots] = useState<Slot[] | null>(null)
  const items = cart?.items ?? []
  const total = cart?.bill?.total ?? 0
  const needsAck = !!cart?.spend_check?.needs_reconfirmation

  useEffect(() => {
    if (payCfg) return
    void api.GET("/api/payments/config").then(({ data }) => setPayCfg((data as PayConfig) ?? null))
  }, [payCfg])

  function clear() {
    setPreview(null); setAck(false); setError(null); setOrder(null); setPay("cod"); setIncognito(false)
    setNotes([]); setGateNote(""); setWhen(""); setSlots(null)
  }

  /** Schedule for later: the server lists the slots this restaurant can honour (inside its hours, 45+ min ahead). */
  async function loadSlots() {
    if (!cart?.restaurant_id) return
    const { data } = await api.GET("/api/restaurants/{restaurant_id}/slots", { params: { path: { restaurant_id: cart.restaurant_id } } })
    setSlots(data?.slots ?? [])
    if (data?.slots?.length && !when) setWhen(data.slots[0].at)
  }

  async function changeQty(dishId: string, q: number) {
    setPreview(null)  // a different cart is a different bill
    setError(null)
    const e = await setQty(dishId, q)
    if (e) setError(e)
  }

  /** A confirmation for exactly the bill on the button; a fresh one unless the last is the same bill and still good. */
  async function confirmation(): Promise<Preview | null> {
    const key = JSON.stringify([total, cart?.cart_hash, incognito, [...notes].sort(), gateNote.trim(), when])
    if (preview && previewKey.current === key && Date.parse(preview.expires_at) - Date.now() > 60_000) return preview
    const { data, error } = await api.POST("/api/orders/preview", {
      body: { incognito, contactless: notes.includes("leave_at_door"), expected_total: total,
              delivery_instructions: notes.filter((n) => n !== "leave_at_door"),
              gate_note: gateNote.trim() || null, scheduled_for: when || null },
    })
    if (!data) {
      const e = errorOf(error)
      if (e.code === "BILL_CHANGED" || PROMISE_BROKEN.has(e.code)) await refresh()
      setError(e.code === "BILL_CHANGED" ? `${e.message}` : e.message)
      return null
    }
    setPreview(data)
    previewKey.current = key
    return data
  }

  function done(o: Order) {
    setOrder(o)
    setPreview(null)
    // a group order room waiting on this checkout links the placed order (app/group/[code]); the live pill listens too
    window.dispatchEvent(new CustomEvent("twiggy:order-placed", { detail: { order_id: o.order_id } }))
    void refresh()
  }

  async function placeCod(p: Preview) {
    const { data, error } = await api.POST("/api/orders", { body: { confirmation_id: p.confirmation_id, acknowledge_high_value: ack } })
    if (!data) {
      const e = errorOf(error)
      if (PROMISE_BROKEN.has(e.code)) { setPreview(null); await refresh() }
      return setError(PROMISE_BROKEN.has(e.code) ? `${e.message} Nothing was placed. Check the bill and tap again.` : e.message)
    }
    done(data)
  }

  /** Online (Razorpay, test keys only): the server checks the order first, Checkout takes the payment, and the
   *  server verifies Razorpay's signature before it marks it paid and places the order. */
  async function payOnline(p: Preview): Promise<void> {
    const made = await api.POST("/api/payments/order", { body: { confirmation_id: p.confirmation_id, acknowledge_high_value: ack } })
    if (!made.data) return setError(errorOf(made.error).message)
    const r = made.data as { razorpay_order_id: string; amount: number; currency: string; key_id: string }
    if (!(await loadCheckout()) || !window.Razorpay) return setError("Could not load the payment window. Try again, or choose pay on delivery.")
    await new Promise<void>((resolve) => {
      const checkout = new window.Razorpay!({
        key: r.key_id, order_id: r.razorpay_order_id, amount: r.amount * 100, currency: r.currency,
        name: "Twiggy", description: `Order total ${rupees(r.amount)}`, theme: { color: "#C4420E" },
        prefill: { name: profile?.name ?? "", email: profile?.email ?? "", contact: profile?.phone ?? "" },
        modal: { ondismiss: () => { setError("Payment not completed. Nothing was charged and nothing was placed. Pay again, or choose pay on delivery."); resolve() } },
        handler: async (res: RazorpayResponse) => {
          const v = await api.POST("/api/payments/verify", { body: res })
          if (!v.data) setError(errorOf(v.error).message)
          else done((v.data as { order: Order }).order)
          resolve()
        },
      })
      checkout.on("payment.failed", (e) => {
        setError(`Payment failed: ${e.error?.description ?? "try again"}. Nothing was placed.`)
      })
      checkout.open()
    })
  }

  /** The one tap: approval of exactly the total on the button. */
  async function placeAndPay() {
    if (needsAck && !ack) return setError("Tick the box above to confirm this order first.")
    setBusy(true)
    setError(null)
    try {
      const p = await confirmation()
      if (!p) return
      if (pay === "online" && payCfg?.enabled) await payOnline(p)
      else await placeCod(p)
    } finally {
      setBusy(false)
    }
  }

  return { cart, items, total, needsAck, profile, preview, ack, setAck, order, error, busy, pay, setPay, incognito,
           setIncognito, notes, setNotes, gateNote, setGateNote, payCfg, clear, changeQty, placeAndPay, when, setWhen,
           slots, loadSlots }
}

/** The cart's content: items, the honest bill, where it goes, the choices, then the placed order. */
const SPICE_WORDS = { milder: "Milder", as_made: "As the kitchen makes it", spicier: "Spicier" } as const

/**
 * Owner audit P2.15: the spice request and a note for the kitchen on one cart line. Requests only: the dish's own
 * allergens and diet still decide what is safe (the server checks), and a note that reads like an instruction to
 * the app is refused by the server with a plain message. Changing it makes a new bill confirmation.
 */
function KitchenRequest({ item }: { item: { dish_id: string; name: string; spice_pref?: string | null; cooking_note?: string | null } }) {
  const { setOptions } = useCart()
  const [open, setOpen] = useState(false)
  const [spice, setSpice] = useState<keyof typeof SPICE_WORDS>((item.spice_pref as keyof typeof SPICE_WORDS) ?? "as_made")
  const [note, setNote] = useState(item.cooking_note ?? "")
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const summary = [item.spice_pref ? SPICE_WORDS[item.spice_pref as keyof typeof SPICE_WORDS] : null, item.cooking_note ? `\u201c${item.cooking_note}\u201d` : null].filter(Boolean).join(" · ")
  async function save() {
    setBusy(true)
    const e = await setOptions(item.dish_id, { spice_pref: spice, cooking_note: note.trim() || null })
    setBusy(false)
    setError(e ?? "")
    if (!e) setOpen(false)
  }
  if (!open) return (
    <p className="type-caption text-ink-2">
      {summary && <span className="text-ink">{summary} · </span>}
      <button type="button" onClick={() => setOpen(true)} className="font-medium text-accent-700 underline-offset-4 hover:underline">
        {summary ? "Change" : "Kitchen request"}
      </button>
    </p>
  )
  return (
    <div className="mt-2 space-y-2 rounded-[13px] bg-surface p-2.5">
      <div className="flex flex-wrap gap-1.5" role="group" aria-label={`Spice for ${item.name}`}>
        {(Object.keys(SPICE_WORDS) as (keyof typeof SPICE_WORDS)[]).map((k) => (
          <Chip key={k} selected={spice === k} onClick={() => setSpice(k)}>{SPICE_WORDS[k]}</Chip>
        ))}
      </div>
      <label className="block type-caption text-ink-2">Note for the kitchen (optional)
        <TextInput value={note} maxLength={80} placeholder="e.g. less oil" onChange={(e) => setNote(e.target.value)} className="mt-1 h-10 w-full" />
      </label>
      {error && <p role="alert" className="type-caption text-warning">{error}</p>}
      <div className="flex gap-2">
        <Button size="sm" onClick={save} disabled={busy}>Save</Button>
        <Button size="sm" variant="secondary" onClick={() => setOpen(false)}>Cancel</Button>
      </div>
    </div>
  )
}

export function CartBody({ c, onTrack }: { c: Checkout; onTrack?: () => void }) {
  if (c.order) return <Placed order={c.order} onTrack={onTrack ?? (() => {})} />
  if (!c.items.length) return <EmptyState art="bag" title="Your cart is empty" headingLevel={3}>Add a dish from a menu, or ask Genie.</EmptyState>
  const toggle = (id: InstructionId) => c.setNotes((n) => (n.includes(id) ? n.filter((x) => x !== id) : [...n, id]))
  return (
    <div className="space-y-fib3">
      <ul className="divide-y divide-hairline">
        {c.items.map((i) => (
          <li key={i.dish_id} className="flex items-center gap-3 py-3 first:pt-0">
            <VegMark type={i.veg_type} />
            <div className="min-w-0 flex-1">
              <p className="type-subhead font-semibold">{i.name}</p>
              {!i.still_safe && (
                <p className="flex items-center gap-1 type-caption text-blocked">
                  <ShieldAlert className="size-3.5 shrink-0" aria-hidden />{inr(i.unsafe_reasons.map((r) => r.message).join(" "))}
                </p>
              )}
              <p className="num type-caption text-ink-2">{rupees(i.unit_price)} each</p>
              {i.still_safe && <KitchenRequest item={i} />}
            </div>
            <Stepper size="sm" quantity={i.quantity} itemName={i.name} onChange={(q) => void c.changeQty(i.dish_id, q)} />
            <span className="num w-16 text-right type-subhead font-semibold">{rupees(i.line_total)}</span>
          </li>
        ))}
      </ul>
      {c.cart?.bill && <BillTable bill={c.cart.bill as Bill} />}
      <ExplainBill />
      <div className="flex items-start gap-fib1 rounded-[16px] bg-white px-fib2 py-3 shadow-(--shadow-card) type-subhead">
        <MapPin className="mt-0.5 size-5 shrink-0 text-accent-600" aria-hidden />
        <p>
          Delivering to <strong className="font-semibold">{c.profile?.address ?? "your saved address"}</strong>
          {c.when ? <>, scheduled for <span className="num">{c.slots?.find((x) => x.at === c.when)?.label ?? "your slot"}</span></>
            : c.cart?.eta ? <>, <span className="num">{c.cart.eta.label}</span></> : null}.
          {c.profile?.rain?.on && <span className="block type-caption text-ink-2">Rain mode: extra time so the rider can ride safely. Same bill, no rain fee.</span>}
        </p>
      </div>
      <fieldset className="space-y-2">
        <legend className="mb-2 type-headline">When</legend>
        <div className="flex flex-wrap gap-2">
          <Chip selected={!c.when} onClick={() => c.setWhen("")}>Now</Chip>
          <Chip selected={!!c.when} icon={<CalendarClock aria-hidden />} onClick={() => void c.loadSlots()}>Schedule for later</Chip>
        </div>
        {c.when && c.slots && c.slots.length > 0 && (
          <label className="block space-y-1 type-caption font-semibold text-ink-2">
            Delivery slot
            <select value={c.when} onChange={(e) => c.setWhen(e.target.value)}
                    className="num h-11 w-full rounded-[13px] bg-surface px-3 type-subhead font-normal text-ink">
              {c.slots.map((s) => <option key={s.at} value={s.at}>{s.label}</option>)}
            </select>
            <span className="block font-normal">Inside the restaurant&rsquo;s hours, at least 45 minutes ahead. Same bill as ordering now.</span>
          </label>
        )}
        {c.slots && c.slots.length === 0 && <p className="type-caption text-ink-2">No delivery slots in the next 24 hours.</p>}
      </fieldset>
      <fieldset className="space-y-2">
        <legend className="mb-2 type-headline">For the rider</legend>
        <div className="flex flex-wrap gap-2">
          {INSTRUCTIONS.map((o) => <Chip key={o.id} selected={c.notes.includes(o.id)} onClick={() => toggle(o.id)}>{o.label}</Chip>)}
        </div>
        <label className="block space-y-1 type-caption font-semibold text-ink-2">
          Gate or landmark note (optional)
          <TextInput value={c.gateNote} maxLength={80} placeholder="Gate 2, blue building" onChange={(e) => c.setGateNote(e.target.value)} className="h-11 w-full" />
        </label>
      </fieldset>
      <label className="flex cursor-pointer items-start gap-3 rounded-[16px] bg-white p-fib2 shadow-(--shadow-card) type-subhead">
        <input type="checkbox" role="switch" checked={c.incognito} onChange={(e) => c.setIncognito(e.target.checked)}
               className="mt-0.5 size-5 shrink-0 accent-accent-600" />
        <span>
          <span className="flex items-center gap-1.5 font-semibold"><EyeOff className="size-4" aria-hidden />Incognito order</span>
          <span className="block type-caption text-ink-2">Kept out of your order history, &ldquo;your usual&rdquo; and Genie&rsquo;s memory.</span>
        </span>
      </label>
      <SaveAsEatlist />
      {c.cart?.warnings?.map((w) => <p key={w} className="rounded-[14px] bg-warning-tint px-fib2 py-2 type-caption text-ink">{w}</p>)}
      <fieldset className="space-y-2">
        <legend className="mb-2 type-headline">How do you want to pay?</legend>
        <PayOption checked={c.pay === "cod"} onChange={() => c.setPay("cod")} icon={<Wallet />}
                   title="Pay on delivery" note="Cash or UPI to the rider at your door" />
        {c.payCfg?.enabled && (
          <PayOption checked={c.pay === "online"} onChange={() => c.setPay("online")} icon={<CreditCard />}
                     title="Pay now (UPI, card, netbanking)" note="Razorpay checkout" />
        )}
        {c.pay === "online" && c.payCfg?.enabled && <PaySheet total={c.total} label={c.payCfg.label ?? "Test mode"} />}
      </fieldset>
      {c.needsAck && (
        <label className="flex items-start gap-3 rounded-[16px] bg-warning-tint p-fib2 type-subhead text-ink ring-1 ring-warning/40">
          <input type="checkbox" className="mt-0.5 size-5 shrink-0 accent-accent-600" checked={c.ack} onChange={(e) => c.setAck(e.target.checked)} />
          <span>{inr((c.cart?.spend_check?.reasons ?? []).join(" "))} Tick to confirm you want to place this {rupees(c.total)} order.</span>
        </label>
      )}
      {c.error && <p role="alert" className="rounded-[14px] bg-blocked-tint px-fib2 py-3 type-subhead text-blocked">{c.error}</p>}
    </div>
  )
}

/** The one button. Its label carries the exact total the tap approves. */
export function CartFooter({ c }: { c: Checkout }) {
  if (c.order || !c.items.length) return null
  const online = c.pay === "online" && c.payCfg?.enabled
  return (
    <div className="space-y-2">
      <Button size="lg" block loading={c.busy} disabled={c.needsAck && !c.ack} onClick={() => void c.placeAndPay()}
              className={cn(online && "bg-ink shadow-none hover:bg-black")}>
        {online && <Lock aria-hidden />}
        {online ? <>Place order and pay <span className="num">{rupees(c.total)}</span></>
                : <>Place order · pay <span className="num">{rupees(c.total)}</span> on delivery</>}
      </Button>
      <p className="text-center type-caption text-ink-2">Tapping approves this exact bill. If it changes, nothing is placed.</p>
    </div>
  )
}

export function CartSheet() {
  const { open, setOpen } = useCart()
  const c = useCheckout()
  const count = c.items.reduce((n, i) => n + i.quantity, 0)
  function onOpenChange(v: boolean) {
    setOpen(v)
    if (!v) c.clear()
  }
  const title = c.order ? "Order placed" : "Your cart"
  const description = c.order ? c.order.restaurant_name
    : c.cart?.restaurant_name ? `${c.cart.restaurant_name} · ${count} item${count === 1 ? "" : "s"}` : "One restaurant at a time"
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent title={title} description={description} footer={<CartFooter c={c} />} side="auto">
        <div className="pt-fib1"><CartBody c={c} onTrack={() => onOpenChange(false)} /></div>
      </SheetContent>
    </Sheet>
  )
}

/** A payment choice: a native radio (keyboard and screen readers get a real radio group) drawn as a tile. */
function PayOption({ checked, onChange, icon, title, note }: {
  checked: boolean; onChange: () => void; icon: React.ReactNode; title: string; note: string
}) {
  return (
    <label className={cn("flex cursor-pointer items-center gap-3 rounded-[16px] bg-white p-fib2 shadow-(--shadow-card) ring-2 transition-[box-shadow] duration-(--duration-fast)",
                         checked ? "ring-accent-600" : "ring-transparent hover:ring-hairline")}>
      <span className={cn("grid size-10 shrink-0 place-items-center rounded-full [&_svg]:size-5", checked ? "bg-accent-50 text-accent-700" : "bg-surface text-ink")} aria-hidden>
        {icon}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block type-subhead font-semibold">{title}</span>
        <span className="block type-caption text-ink-2">{note}</span>
      </span>
      <input type="radio" name="pay" checked={checked} onChange={onChange}
             className="size-5 shrink-0 cursor-pointer appearance-none rounded-full ring-2 ring-[#C7C7CC] ring-inset transition-[box-shadow] checked:ring-[6px] checked:ring-accent-600" />
    </label>
  )
}

/**
 * Twiggy's own pay sheet, shown before Razorpay's Checkout opens: the amount, who is paid, and one small label
 * from the server ("Test mode") beside it: the only place the site mentions test mode (Razorpay's own window shows
 * its test banner too). The amount is the server's confirmed total.
 */
function PaySheet({ total, label }: { total: number; label: string }) {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    box.current?.scrollIntoView({ block: "nearest", behavior: still ? "auto" : "smooth" })
  }, [])
  return (
    <div ref={box} className="scroll-mb-fib2 overflow-hidden rounded-[20px] bg-ink text-white shadow-(--shadow-float)">
      <div className="flex items-center justify-between px-fib3 pt-fib2">
        <span className="type-eyebrow text-white/70">Twiggy Pay</span>
        <span className="rounded-full bg-white/15 px-2.5 py-0.5 type-caption font-semibold">{label}</span>
      </div>
      <p className="num px-fib3 pt-1 text-[2rem] font-semibold tracking-tight">{rupees(total)}</p>
      <p className="flex items-center gap-1.5 px-fib3 pt-1 pb-fib2 type-caption text-white/70">
        <ShieldCheck className="size-4 shrink-0" aria-hidden />to Twiggy via Razorpay · the confirmed total, nothing added
      </p>
      <p className="border-t border-white/15 px-fib3 py-fib2 type-caption text-white/85">
        Test mode: use UPI <span className="font-semibold">success@razorpay</span> or card <span className="num font-semibold">4100 2800 0000 1007</span> (any future date, any CVV).
        The QR is not a real UPI QR.
      </p>
    </div>
  )
}

function Placed({ order, onTrack }: { order: Order; onTrack: () => void }) {
  return (
    <div className="space-y-fib3 text-center">
      <svg viewBox="0 0 64 64" className="mx-auto size-20 animate-pop" aria-hidden>
        <circle cx="32" cy="32" r="30" fill="var(--color-veg-tint)" />
        <circle cx="32" cy="32" r="22" fill="var(--color-veg)" />
        <path className="draw-check" d="M22 33l7 7 14-15" fill="none" stroke="#fff" strokeWidth="4.5" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <div className="space-y-1">
        <p className="type-title">Order placed</p>
        <p className="type-subhead">#{order.order_id} from {order.restaurant_name}</p>
        <p className="num type-subhead text-ink-2">
          {order.payment_method === "online" ? `Paid online ${rupees(order.bill.total)}`
            : `Pay on delivery: ${rupees(order.bill.total)}`}
        </p>
        {order.scheduled_for && <p className="num type-subhead">Scheduled: arrives about {new Date(order.scheduled_for).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Kolkata" })}</p>}
        {order.payment_reference && <p className="type-caption text-ink-2">Payment id <span className="num font-semibold">{order.payment_reference}</span> (Razorpay test mode)</p>}
        <p className="type-subhead">Delivering to {order.delivery_address}</p>
      </div>
      <Button size="lg" block nativeButton={false} render={<Link href={`/orders/${order.order_id}`} />} onClick={onTrack}>
        Track your order
      </Button>
    </div>
  )
}


/**
 * "Save cart as..." (Phase 4.5 B7): names the cart as an eatlist (POST /api/eatlists, the same service Genie's
 * save_eatlist tool uses). Reordering it later refills the cart with every dish checked again, then the usual
 * preview and yes; saving never orders anything.
 */
function SaveAsEatlist() {
  const [open, setOpen] = useState(false)
  const [name, setName] = useState("")
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null)
  async function save() {
    const { data, error } = await api.POST("/api/eatlists", { body: { name: name.trim() } })
    if (error || !data) return setNote({ ok: false, text: errorOf(error).message })
    setNote({ ok: true, text: `Saved as “${data.name}”. Find it under Profile, Favourites, or ask Genie to order it.` })
    setOpen(false); setName("")
  }
  return (
    <div className="space-y-2">
      {open ? (
        <form className="flex flex-wrap items-end gap-2 rounded-[16px] bg-white p-fib2 shadow-(--shadow-card)"
              onSubmit={(e) => { e.preventDefault(); void save() }}>
          <label className="min-w-0 flex-1 space-y-1 type-caption font-semibold text-ink-2">
            Save this cart as
            <TextInput autoFocus value={name} maxLength={60} placeholder="Monday light lunch" onChange={(e) => setName(e.target.value)} className="h-11 w-full" />
          </label>
          <Button type="submit" className="h-11" disabled={!name.trim()}>Save</Button>
          <Button type="button" variant="tertiary" className="h-11" onClick={() => setOpen(false)}>Cancel</Button>
        </form>
      ) : (
        <Button variant="tertiary" className="h-11 px-0" onClick={() => { setNote(null); setOpen(true) }}>
          <Heart aria-hidden />Save cart as an eatlist
        </Button>
      )}
      {note && <p role={note.ok ? "status" : "alert"} className={note.ok ? "type-caption text-veg" : "type-caption text-blocked"}>{note.text}</p>}
    </div>
  )
}

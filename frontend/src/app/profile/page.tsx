"use client"
/**
 * Account page (round 2, 25 Dec 2026). A header card (avatar, name, phone and email, member since, Edit profile, Log out);
 * then the account sections, each with its own URL (/profile?section=orders, favourites, addresses, passport,
 * activity, assistants, notifications, app) so the header's profile menu can link straight to one.
 *   Desktop: a left menu and the chosen section on the right (Orders when none is chosen).
 *   Phone: /profile is a plain list; a row opens its section, with a back link to the list.
 * The Food Safety Passport is what Twiggy enforces for this user: edits go through PATCH /api/me and the commerce
 * layer re-checks the cart on read. Favourites are the saved eatlists (GET /api/eatlists); adding one to the cart goes
 * through POST /api/eatlists/{name}/reorder, which re-checks every dish against today's passport.
 */
import { Suspense, useEffect, useId, useState } from "react"
import Link from "next/link"
import { useSearchParams } from "next/navigation"
import {
  BellRing, Check, ChevronLeft, ChevronRight, Flame, Heart, LogOut, MapPin, Package, Pencil, Plus, ShieldCheck, ShieldX,
  PlugZap, ScrollText, Smartphone, Star, Trash2,
} from "lucide-react"
import { Button } from "@/components/ds/button"
import { Chip } from "@/components/ds/chip"
import { InfoToggle } from "@/components/ds/info-toggle"
import { NotVerifiedChip } from "@/components/twiggy/not-verified"
import { EmptyState } from "@/components/ds/empty-state"
import { VegMark } from "@/components/ds/food"
import { Pill } from "@/components/ds/pill"
import { Skeleton } from "@/components/ds/skeleton"
import { Field, FormNote, TextInput } from "@/components/ds/field"
import { ALLERGENS, api, DIETS, errorOf, type Order } from "@/lib/api/client"
import { useCart } from "@/lib/cart"
import { useSession } from "@/lib/session"
import { cn, prettyPhone, rupees } from "@/lib/utils"
import { labelOf, type Address } from "@/components/twiggy/address-picker"
import { allergenLabel } from "@/components/twiggy/food-bits"
import { isIndianMobile, PhoneField } from "@/components/twiggy/auth-form"
import { ActivityLog } from "@/components/twiggy/activity-log"
import { Assistants } from "@/components/twiggy/assistants"
import { NotificationSettings } from "@/components/twiggy/notify-bits"
import { InstallHint } from "@/components/twiggy/pwa"
import { TasteMemory } from "@/components/twiggy/taste-memory"

const DIET_RULE: Record<string, string> = {
  veg: "Only dishes marked vegetarian. No egg, meat or fish.",
  eggetarian: "Vegetarian dishes and dishes with egg. No meat or fish.",
  jain: "Only dishes the restaurant marks Jain friendly (no onion, garlic or root vegetables).",
  nonveg: "Every dish is allowed by diet; allergens are still checked.",
}
const HIGH_VALUE = 2000

const SECTIONS = [
  { id: "orders", label: "Orders", hint: "Past orders and live status", icon: Package },
  { id: "favourites", label: "Favourites", hint: "Saved carts, one tap to reorder", icon: Heart },
  { id: "addresses", label: "Addresses", hint: "Where your orders go", icon: MapPin },
  { id: "passport", label: "Food passport", hint: "Diet, allergies, spice, budget, taste memory", icon: ShieldCheck },
  { id: "activity", label: "What the AI did", hint: "Every action, blocked attempt and confirmation", icon: ScrollText },
  { id: "assistants", label: "Connected apps", hint: "Assistants that can act for you, and what they may do", icon: PlugZap },
  { id: "notifications", label: "Notifications", hint: "What we tell you, and how", icon: BellRing },
  { id: "app", label: "App", hint: "Install Twiggy on this device", icon: Smartphone },
] as const
type SectionId = (typeof SECTIONS)[number]["id"]

export default function ProfilePage() {
  return <Suspense><Account /></Suspense>
}

function Account() {
  const { profile, logout } = useSession()
  const asked = useSearchParams().get("section")
  const chosen = SECTIONS.find((s) => s.id === asked)?.id ?? null
  const shown: SectionId = chosen ?? "orders" // desktop shows Orders when nothing is chosen
  if (!profile) return null

  const logOut = () => { void logout().then(() => window.location.replace("/")) }
  const since = profile.member_since
    ? new Date(profile.member_since).toLocaleDateString("en-IN", { month: "long", year: "numeric" }) : null

  return (
    <div className="page max-w-5xl py-fib3 md:py-fib4">
      <AccountHeader onLogOut={logOut} since={since} />

      <div className="mt-fib3 md:mt-fib4 md:grid md:grid-cols-[15rem_1fr] md:items-start md:gap-fib4">
        {/* the menu: the whole page on a phone with no section chosen, the left column on desktop */}
        <nav aria-label="Account" className={cn(chosen && "hidden md:block", "md:sticky md:top-24")}>
          <ul className="overflow-hidden rounded-card bg-white shadow-(--shadow-card) md:space-y-0.5 md:overflow-visible md:bg-transparent md:shadow-none">
            {SECTIONS.map((s) => {
              const active = s.id === shown
              return (
                <li key={s.id} className="border-b border-hairline last:border-0 md:border-0">
                  <Link href={`/profile?section=${s.id}`} scroll={false} aria-current={active ? "page" : undefined}
                        className={cn("flex min-h-14 items-center gap-fib2 px-fib2 py-2 hover:bg-surface md:min-h-11 md:rounded-[14px] md:px-3",
                                      active && "md:bg-surface md:font-semibold")}>
                    <s.icon className={cn("size-5 shrink-0 text-ink-2", active && "md:text-accent-600")} aria-hidden />
                    <span className="min-w-0 flex-1">
                      <span className="block type-subhead font-medium md:font-[inherit]">{s.label}</span>
                      <span className="block truncate type-caption text-ink-2 md:hidden">{s.hint}</span>
                    </span>
                    <ChevronRight className="size-4 shrink-0 text-ink-2 md:hidden" aria-hidden />
                  </Link>
                </li>
              )
            })}
          </ul>
        </nav>

        {/* the chosen section; on a phone only once one is chosen */}
        <div className={cn("min-w-0", !chosen && "hidden md:block")}>
          {chosen && (
            <Link href="/profile" scroll={false}
                  className="mb-fib2 inline-flex min-h-11 items-center gap-1 rounded-full pr-3 type-subhead font-semibold text-accent-700 md:hidden">
              <ChevronLeft className="size-4" aria-hidden />Account
            </Link>
          )}
          <Section id={shown} />
        </div>
      </div>
    </div>
  )
}

/** Initials for the avatar: first letters of the first and last name (one for a single name), else the email's. */
function initialsOf(name: string | null | undefined, email: string | null | undefined): string {
  const words = (name ?? "").trim().split(/\s+/).filter(Boolean)
  if (words.length > 1) return (words[0][0] + words[words.length - 1][0]).toUpperCase()
  return (words[0]?.[0] ?? email?.trim()[0] ?? "Y").toUpperCase()
}

/** The last 10 digits, so "+91 98765 43210" and "9876543210" compare equal. */
const national = (raw: string | null | undefined) => (raw ?? "").replace(/\D/g, "").slice(-10)

/**
 * The account header: one curd-white card. Avatar, the name on one line (truncates), one muted meta row
 * (phone, its verification chip, email), and "Member since". Edit profile and Log out sit on the right on desktop
 * and full width under the details on a phone. Edit profile opens a form in the card for the name and the number;
 * a new number goes through PUT /api/me/phone, the same check as the sign-up step.
 */
function AccountHeader({ onLogOut, since }: { onLogOut: () => void; since: string | null }) {
  const { profile, update, refresh } = useSession()
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState("")
  const [phone, setPhone] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const formId = useId()
  if (!profile) return null

  const phoneChanged = national(phone) !== national(profile.phone)
  const phoneOk = !phone.trim() ? !profile.phone : isIndianMobile(phone)

  function openEdit() {
    setName(profile?.name ?? "")
    setPhone(national(profile?.phone))
    setError(null); setNote(null)
    setEditing(true)
  }

  async function save(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true); setError(null)
    if (name.trim() !== (profile?.name ?? "")) {
      const err = await update({ name: name.trim() })
      if (err) { setBusy(false); return setError(err) }
    }
    let saidAboutPhone: string | null = null
    if (phone.trim() && phoneChanged) {
      const { data, error } = await api.PUT("/api/me/phone", { body: { phone } })
      if (!data) { setBusy(false); return setError(errorOf(error).message) }
      const d = data as { message: string; verified: boolean }
      if (!d.verified) saidAboutPhone = d.message  // no texting: saved, not verified, said in one line
      await refresh()
    }
    setBusy(false)
    setEditing(false)
    setNote(saidAboutPhone)
  }

  return (
    <header className="rounded-card bg-white p-fib3 shadow-(--shadow-card) md:px-fib4 md:py-fib3">
      <div className="grid grid-cols-[4rem_minmax(0,1fr)] gap-x-fib2 md:grid-cols-[4rem_minmax(0,1fr)_auto] md:gap-x-fib3">
        <span aria-hidden className="row-span-2 grid size-16 place-items-center self-center rounded-full bg-accent-600 text-[1.375rem] font-semibold tracking-[0.02em] text-white md:row-span-3">
          {initialsOf(profile.name, profile.email)}
        </span>
        <h1 className="self-end truncate text-[1.25rem] font-semibold leading-tight tracking-[-0.01em] md:text-[1.375rem]" title={profile.name || undefined}>
          {profile.name || "Your profile"}
        </h1>
        <div className="col-span-2 row-start-3 mt-fib2 flex min-w-0 flex-wrap items-center gap-x-2 type-subhead text-ink-2 md:col-span-1 md:col-start-2 md:row-start-2 md:mt-0.5">
          {profile.phone && (
            <>
              <span className="num">{prettyPhone(profile.phone)}</span>
              {profile.phone_verified ? <Pill size="sm"><Check aria-hidden />Verified</Pill> : <NotVerifiedChip />}
              <span aria-hidden className="hidden md:inline">·</span>
            </>
          )}
          <span className="min-w-0 max-w-full basis-full truncate md:basis-auto">{profile.email}</span>
        </div>
        {since && (
          <p className="col-start-2 row-start-2 self-start type-caption text-ink-2 md:row-start-3 md:mt-0.5">Member since {since}</p>
        )}
        <div className="col-span-2 mt-fib3 grid gap-2 md:col-span-1 md:col-start-3 md:row-span-3 md:row-start-1 md:mt-0 md:flex md:items-center md:self-center">
          <Button variant="secondary" className="w-full md:w-auto" aria-expanded={editing} aria-controls={formId}
                  onClick={() => (editing ? setEditing(false) : openEdit())}>
            <Pencil aria-hidden />Edit profile
          </Button>
          {/* a full page load to the first page: every per-user state (cart, Genie chat, caches) starts clean */}
          <Button variant="ghost" className="w-full md:w-auto" onClick={onLogOut}><LogOut aria-hidden />Log out</Button>
        </div>
      </div>

      {note && <FormNote tone="note" className="mt-fib2">{note}</FormNote>}

      <div id={formId} hidden={!editing}>
        {editing && (
          <form onSubmit={save} noValidate className="mt-fib3 border-t border-hairline pt-fib3">
            <div className="grid gap-fib2 md:grid-cols-2">
              <Field id="acct-name" label="Your name">
                <TextInput id="acct-name" value={name} maxLength={120} autoComplete="name" autoFocus onChange={(e) => setName(e.target.value)} />
              </Field>
              <PhoneField id="acct-phone" value={phone} onChange={setPhone}
                          hint="Your delivery partner calls this number. We can't text codes yet, so a new number is saved as not verified." />
            </div>
            {error && <FormNote tone="error" className="mt-fib2">{error}</FormNote>}
            <div className="mt-fib2 flex flex-col gap-2 md:flex-row">
              <Button type="submit" loading={busy} disabled={!name.trim() || !phoneOk}>Save changes</Button>
              <Button type="button" variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
            </div>
          </form>
        )}
      </div>
    </header>
  )
}

function Section({ id }: { id: SectionId }) {
  switch (id) {
    case "orders": return <Orders />
    case "favourites": return <Favourites />
    case "addresses": return <SavedAddresses />
    case "passport": return <div className="space-y-fib3"><Passport /><TasteMemory /></div>
    case "activity": return (
      <Panel title="What the AI did" icon={ScrollText}
             help="Every search, cart change and order, by you, Genie or a connected app, as the server recorded it. Blocked attempts show why.">
        <ActivityLog />
      </Panel>
    )
    case "assistants": return (
      <Panel title="Connected apps" icon={PlugZap}
             help="Genie and MCP apps act with their own keys. Each key shows what it may do and what it last did; revoking works at once.">
        <Assistants />
      </Panel>
    )
    case "notifications": return <NotificationSettings />
    case "app": return (
      <Panel title="Twiggy app" icon={Smartphone}>
        <div className="space-y-fib1 rounded-card bg-white p-fib3 shadow-(--shadow-card)"><InstallHint /></div>
      </Panel>
    )
  }
}

function Panel({ title, icon: Icon, action, help, children }: {
  title: string; icon: typeof Package; action?: React.ReactNode; help?: React.ReactNode; children: React.ReactNode
}) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="space-y-fib2">
      <div className="flex min-h-11 items-center justify-between gap-fib2">
        <h2 id={id} className="flex items-center gap-2 type-headline"><Icon className="size-5 text-accent-600" aria-hidden />{title}</h2>
        {action}
      </div>
      {help && <p className="-mt-fib1 type-subhead text-ink-2">{help}</p>}
      {children}
    </section>
  )
}

function Orders() {
  const [orders, setOrders] = useState<Order[] | null>(null)
  useEffect(() => { void api.GET("/api/orders").then(({ data }) => setOrders(data ?? [])) }, [])
  return (
    <Panel title="Orders" icon={Package} help="Food + one delivery fee + GST. Nothing else, ever.">
      {orders === null ? (
        <Skeleton className="h-20 rounded-card" />
      ) : orders.length === 0 ? (
        <EmptyState art="orders" title="No orders yet" headingLevel={3}>Your first one shows up here with its live status.</EmptyState>
      ) : (
        <ul className="divide-y divide-hairline overflow-hidden rounded-card bg-white shadow-(--shadow-card)">
          {orders.slice(0, 20).map((o) => (
            <li key={o.order_id}>
              <Link href={`/orders/${o.order_id}`} className="flex items-center gap-fib2 px-fib3 py-fib2 hover:bg-surface">
                <span className="min-w-0 flex-1">
                  <span className="block truncate type-subhead font-semibold">{o.restaurant_name}</span>
                  <span className="num block truncate type-caption text-ink-2">
                    {new Date(o.placed_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })} · {o.items.length} item{o.items.length > 1 ? "s" : ""}
                  </span>
                  {(() => { // P2.17: the ratings given, in the order list
                    const r = o.delivery?.rating as { food?: number; packaging?: number | null; rider?: number } | null | undefined
                    return r?.food ? (
                      <span className="num block type-caption text-ink-2">
                        Rated: food {r.food}/5{r.packaging ? ` · packaging ${r.packaging}/5` : ""} · rider {r.rider}/5
                      </span>
                    ) : null
                  })()}
                </span>
                <span className="text-right">
                  <span className="num block type-subhead font-semibold">{rupees(o.bill.total)}</span>
                  <span className="block type-caption capitalize text-ink-2">{o.status.replaceAll("_", " ").toLowerCase()}</span>
                </span>
                <ChevronRight className="size-4 shrink-0 text-ink-2" aria-hidden />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}

type Eatlist = { id: number; name: string; restaurant_id: string; items: { dish_id: string; quantity: number }[]; created_at: string }
type MenuNames = { restaurant: string; dishes: Record<string, string> }

/** The eatlists, with restaurant and dish names from each restaurant's menu (one request per restaurant). */
async function fetchFavourites(): Promise<{ lists: Eatlist[]; names: Record<string, MenuNames> }> {
  const { data } = await api.GET("/api/eatlists")
  const lists = (data ?? []) as Eatlist[]
  const ids = [...new Set(lists.map((e) => e.restaurant_id))]
  const menus = await Promise.all(ids.map((rid) =>
    api.GET("/api/restaurants/{restaurant_id}/menu", { params: { path: { restaurant_id: rid } } })))
  const names: Record<string, MenuNames> = {}
  menus.forEach(({ data: m }, i) => {
    if (m) names[ids[i]] = { restaurant: m.restaurant.name,
                             dishes: Object.fromEntries(m.categories.flatMap((c) => c.dishes).map((d) => [d.id, d.name])) }
  })
  return { lists, names }
}

/** Saved carts (eatlists). "Add to cart" refills the cart; every dish is re-checked, unsafe ones are skipped. */
function Favourites() {
  const { cart, refresh, setOpen } = useCart()
  const [lists, setLists] = useState<Eatlist[] | null>(null)
  const [names, setNames] = useState<Record<string, MenuNames>>({})
  const [newName, setNewName] = useState("")
  const [msg, setMsg] = useState<{ tone: "ok" | "warn"; text: string } | null>(null)
  const [busy, setBusy] = useState(false)

  const load = () => void fetchFavourites().then(({ lists, names }) => { setLists(lists); setNames(names) })
  useEffect(load, [])

  async function saveCart() {
    setBusy(true)
    setMsg(null)
    const { error } = await api.POST("/api/eatlists", { body: { name: newName.trim() } })
    setBusy(false)
    if (error) return setMsg({ tone: "warn", text: errorOf(error).message })
    setNewName("")
    setMsg({ tone: "ok", text: "Saved to your favourites." })
    void load()
  }

  async function reorder(e: Eatlist) {
    setBusy(true)
    setMsg(null)
    const { data, error } = await api.POST("/api/eatlists/{name}/reorder", { params: { path: { name: e.name } } })
    setBusy(false)
    if (error || !data) return setMsg({ tone: "warn", text: errorOf(error).message })
    await refresh()
    const skipped = data.skipped as { dish_id: string; reason: string }[]
    setMsg(skipped.length
      ? { tone: "warn", text: `Added ${data.added.length}; skipped ${skipped.length}: ${skipped.map((s) => s.reason).join(" ")}` }
      : { tone: "ok", text: `Added ${data.added.length} dish${data.added.length === 1 ? "" : "es"} to your cart.` })
    if (data.added.length) setOpen(true)
  }

  const canSave = (cart?.items.length ?? 0) > 0
  return (
    <Panel title="Favourites" icon={Heart} help="Saved carts. Each dish is checked against your passport again when you reorder.">
      {canSave && (
        <form className="flex flex-wrap items-end gap-2 rounded-card bg-white p-fib2 shadow-(--shadow-card)"
              onSubmit={(ev) => { ev.preventDefault(); void saveCart() }}>
          <label className="min-w-0 flex-1 space-y-1 type-caption font-semibold text-ink-2">
            Save the cart you have now as
            <TextInput value={newName} maxLength={60} placeholder="Friday dinner" onChange={(ev) => setNewName(ev.target.value)} className="h-11 w-full" />
          </label>
          <Button type="submit" className="h-11" disabled={busy || !newName.trim()}><Plus aria-hidden />Save</Button>
        </form>
      )}
      {msg && <p role="status" className={cn("rounded-[14px] px-fib2 py-2 type-subhead", msg.tone === "ok" ? "bg-safe-tint text-ink" : "bg-warning-tint text-ink")}>{msg.text}</p>}
      {lists === null ? (
        <Skeleton className="h-20 rounded-card" />
      ) : lists.length === 0 ? (
        <EmptyState art="orders" title="No favourites yet" headingLevel={3}>
          {canSave ? "Name the cart above to keep it." : "Fill a cart, then save it here to reorder it in one tap."}
        </EmptyState>
      ) : (
        <ul className="divide-y divide-hairline overflow-hidden rounded-card bg-white shadow-(--shadow-card)">
          {lists.map((e) => {
            const n = names[e.restaurant_id]
            const dishes = e.items.map((i) => `${i.quantity > 1 ? `${i.quantity} × ` : ""}${n?.dishes[i.dish_id] ?? i.dish_id}`).join(", ")
            return (
              <li key={e.id} className="flex items-center gap-fib2 px-fib3 py-fib2">
                <span className="min-w-0 flex-1">
                  <span className="block truncate type-subhead font-semibold">{e.name}</span>
                  <span className="block truncate type-caption text-ink-2">{n ? `${n.restaurant} · ` : ""}{dishes}</span>
                </span>
                <Button variant="secondary" className="h-11 shrink-0" disabled={busy} onClick={() => reorder(e)}>
                  Add to cart<span className="sr-only">: {e.name}</span>
                </Button>
              </li>
            )
          })}
        </ul>
      )}
    </Panel>
  )
}

function Passport() {
  const { profile, update } = useSession()
  const { refresh } = useCart()
  const [editing, setEditing] = useState(false)
  if (!profile) return null
  const diet = DIETS.find((d) => d.value === profile.diet)?.label ?? profile.diet

  return (
    <section aria-labelledby="passport" className="overflow-hidden rounded-card bg-white shadow-(--shadow-card)">
      <div className="flex flex-wrap items-center gap-x-2 px-fib3 pt-fib2 pb-fib1">
        <span className="grid size-10 shrink-0 place-items-center rounded-full bg-safe-tint text-veg" aria-hidden>
          <ShieldCheck className="size-5" />
        </span>
        <h2 id="passport" className="min-w-0 flex-1 type-headline">Food Safety Passport</h2>
        <InfoToggle label="How the passport works">
          <ul className="mb-fib1 list-disc space-y-1 rounded-[14px] bg-surface py-fib2 pr-fib2 pl-fib4 type-caption text-ink-2">
            <li><b className="text-ink">Diet:</b> {DIET_RULE[profile.diet]}</li>
            <li><b className="text-ink">Allergies:</b> blocked when the restaurant lists the allergen, and also when the dish name suggests it
              (shown as &ldquo;may contain&rdquo;). Fish Fry dishes list no allergens, so the name check matters.</li>
            <li><b className="text-ink">Spice:</b> used to sort and suggest, never to block.</li>
            <li><b className="text-ink">Budget:</b> Genie asks again before any order above your budget, above {rupees(HIGH_VALUE)}, or past
              your daily cap of {rupees(profile.daily_spend_cap)}. Always on the final total.</li>
            <li>A prompt or a restaurant&rsquo;s description cannot switch any of this off.</li>
          </ul>
        </InfoToggle>
        <Button variant={editing ? "primary" : "secondary"} className="h-11 shrink-0" onClick={() => setEditing(!editing)}>
          {editing ? "Done" : <><Pencil aria-hidden />Edit</>}
        </Button>
        <p className="-mt-1 basis-full pl-12 type-caption text-ink-2">Enforced on every order, by our servers.</p>
      </div>
      {editing ? (
        <PassportEditor onSaved={() => { setEditing(false); void refresh() }} update={update} />
      ) : (
        <dl className="divide-y divide-hairline border-t border-hairline">
          <Row label="Diet" value={<span className="inline-flex items-center gap-2"><span aria-hidden><VegMark type={profile.diet === "nonveg" ? "nonveg" : profile.diet === "eggetarian" ? "egg" : "veg"} /></span>{diet}</span>} />
          <Row label="Allergies" value={profile.allergens.length
            ? <span className="flex flex-wrap gap-1.5">{profile.allergens.map((a) => <Pill key={a} tone="blocked" size="sm"><ShieldX aria-hidden />{allergenLabel(a)}</Pill>)}</span>
            : <span className="text-ink-2">None</span>} />
          <Row label="Spice" value={<span className="inline-flex items-center gap-1"><Flame className="size-4 text-accent-600" aria-hidden /><span className="num">{profile.spice_tolerance}</span> of 5</span>} />
          <Row label="Budget" value={<span><span className="num">{rupees(profile.default_budget)}</span><span className="text-ink-2"> per order</span></span>} />
        </dl>
      )}
    </section>
  )
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex min-h-13 items-center gap-fib2 px-fib3 py-2">
      <dt className="w-24 shrink-0 type-subhead text-ink-2">{label}</dt>
      <dd className="min-w-0 flex-1 type-subhead font-semibold">{value}</dd>
    </div>
  )
}

function PassportEditor({ onSaved, update }: { onSaved: () => void; update: (p: Record<string, unknown>) => Promise<string | null> }) {
  const { profile } = useSession()
  const [diet, setDiet] = useState(profile!.diet)
  const [allergens, setAllergens] = useState<string[]>(profile!.allergens)
  const [spice, setSpice] = useState(profile!.spice_tolerance)
  const [budget, setBudget] = useState(profile!.default_budget)
  const [error, setError] = useState<string | null>(null)

  async function save() {
    const err = await update({ diet, allergens, spice_tolerance: spice, default_budget: budget })
    if (err) return setError(err)
    onSaved()
  }

  return (
    <div className="space-y-fib3 border-t border-hairline p-fib3">
      <fieldset className="space-y-2">
        <legend className="mb-2 type-subhead font-semibold">Diet</legend>
        <div className="flex flex-wrap gap-2">
          {DIETS.map((d) => <Chip key={d.value} selected={diet === d.value} onClick={() => setDiet(d.value)}>{d.label}</Chip>)}
        </div>
      </fieldset>
      <fieldset className="space-y-2">
        <legend className="mb-2 type-subhead font-semibold">Allergies</legend>
        <div className="flex flex-wrap gap-2">
          {ALLERGENS.map((a) => {
            const on = allergens.includes(a.value)
            return <Chip key={a.value} selected={on}
                         onClick={() => setAllergens((xs) => (on ? xs.filter((x) => x !== a.value) : [...xs, a.value]))}>{a.label}</Chip>
          })}
        </div>
      </fieldset>
      <label className="block space-y-2 type-subhead font-semibold">
        Spice comfort: <span className="num">{spice}</span> of 5
        <input type="range" min={0} max={5} value={spice} onChange={(e) => setSpice(Number(e.target.value))} className="block w-full accent-accent-600" />
      </label>
      <label className="block space-y-2 type-subhead font-semibold">
        Budget per order (₹)
        <TextInput type="number" min={50} max={100000} step={50} value={budget} onChange={(e) => setBudget(Number(e.target.value))}
                   className="num w-40" />
      </label>
      {error && <p role="alert" className="rounded-[14px] bg-blocked-tint px-fib2 py-2 type-subhead text-blocked">{error}</p>}
      <Button size="lg" onClick={save}>Save passport</Button>
    </div>
  )
}

/** The saved delivery addresses: deliver here (default), edit (the /location step with its pin), delete. */
function SavedAddresses() {
  const { profile, refresh } = useSession()
  const { refresh: refreshCart } = useCart()
  const [busy, setBusy] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const list = profile?.addresses ?? []

  async function act(a: Address, what: "default" | "delete") {
    if (what === "delete" && !window.confirm(`Delete the ${labelOf(a)} address (${a.one_line})?`)) return
    setBusy(a.id)
    setError(null)
    const { error } = what === "default"
      ? await api.POST("/api/me/addresses/{address_id}/default", { params: { path: { address_id: a.id } } })
      : await api.DELETE("/api/me/addresses/{address_id}", { params: { path: { address_id: a.id } } })
    if (error) setError(errorOf(error).message)
    await refresh()
    void refreshCart()
    setBusy(null)
  }

  const small = "inline-flex min-h-11 items-center gap-1.5 rounded-full px-3 type-subhead font-semibold text-accent-700 hover:bg-surface disabled:opacity-50"
  return (
    <Panel title="Addresses" icon={MapPin} help="Orders go only to the address marked “Delivering here”. Genie and connected apps cannot send another one."
           action={<Link href="/location?mode=add&next=%2Fprofile%3Fsection%3Daddresses" className={small}><Plus className="size-4" aria-hidden />Add address</Link>}>
      {list.length ? (
        <ul className="divide-y divide-hairline overflow-hidden rounded-card bg-white shadow-(--shadow-card)">
          {list.map((a) => (
            <li key={a.id} className="px-fib3 py-fib2">
              <p className="flex flex-wrap items-center gap-2 type-subhead font-semibold">
                {labelOf(a)}{a.is_default && <Pill tone="safe" size="sm">Delivering here</Pill>}
              </p>
              <p className="type-subhead text-ink-2">{a.one_line}</p>
              <div className="-ml-3 mt-1 flex flex-wrap gap-1">
                {!a.is_default && (
                  <button type="button" className={small} disabled={busy !== null} onClick={() => act(a, "default")}>
                    <Star className="size-4" aria-hidden />Deliver here<span className="sr-only">: {labelOf(a)}</span>
                  </button>
                )}
                <Link href={`/location?edit=${a.id}&next=%2Fprofile%3Fsection%3Daddresses`} className={small}><Pencil className="size-4" aria-hidden />Edit<span className="sr-only"> {labelOf(a)}</span></Link>
                <button type="button" className={small} disabled={busy !== null} onClick={() => act(a, "delete")}>
                  <Trash2 className="size-4" aria-hidden />Delete<span className="sr-only"> {labelOf(a)}</span>
                </button>
              </div>
            </li>
          ))}
        </ul>
      ) : <p className="rounded-card bg-white p-fib3 type-subhead text-ink-2 shadow-(--shadow-card)">No saved address yet: deliveries go to the {profile?.city} city centre. Add your address for exact delivery times.</p>}
      {error && <p role="alert" className="type-subhead text-blocked">{error}</p>}
    </Panel>
  )
}

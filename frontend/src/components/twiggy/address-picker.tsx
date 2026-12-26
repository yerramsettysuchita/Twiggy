"use client"
/**
 * "Deliver to": the saved addresses, one tap to deliver to another (POST /api/me/addresses/{id}/default), and a way
 * to add one (the /location step, with the map pin). The server owns the delivery point: orders take the address from
 * the profile only, so Genie and MCP clients can never send food somewhere else.
 */
import { useState } from "react"
import Link from "next/link"
import { usePathname } from "next/navigation"
import { Check, MapPin, Plus } from "lucide-react"
import { Spinner } from "@/components/ds/button"
import { FormNote } from "@/components/ds/field"
import { Sheet, SheetContent } from "@/components/ds/sheet"
import { api, errorOf, type Schemas } from "@/lib/api/client"
import { useCart } from "@/lib/cart"
import { useSession } from "@/lib/session"
import { useUi } from "@/lib/ui-state"
import { cn } from "@/lib/utils"

export type Address = Schemas["AddressOut"]
export const labelOf = (a: Pick<Address, "label">) => (a.label === "home" ? "Home" : a.label === "work" ? "Work" : "Other")

export function AddressPicker() {
  const { addressOpen, setAddressOpen } = useUi()
  const { profile, refresh } = useSession()
  const { refresh: refreshCart } = useCart()
  const path = usePathname()
  const [saving, setSaving] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function choose(a: Address) {
    if (a.is_default) return setAddressOpen(false)
    setSaving(a.id)
    setError(null)
    const { error } = await api.POST("/api/me/addresses/{address_id}/default", { params: { path: { address_id: a.id } } })
    if (error) {
      setSaving(null)
      return setError(errorOf(error).message)
    }
    await refresh()
    void refreshCart() // a new address can change delivery fees in the cart
    setSaving(null)
    setAddressOpen(false)
  }

  const list = profile?.addresses ?? []
  return (
    <Sheet open={addressOpen} onOpenChange={setAddressOpen}>
      <SheetContent title="Deliver to" description="Delivery times and fees use the distance from the restaurant to this address.">
        <div className="space-y-fib2">
          <ul className="space-y-fib1" aria-label="Saved addresses">
            {list.map((a) => (
              <li key={a.id}>
                <button type="button" onClick={() => choose(a)} disabled={saving !== null} aria-current={a.is_default || undefined}
                        className={cn("flex w-full items-start gap-fib2 rounded-card bg-surface p-fib2 text-left",
                                      "transition-[box-shadow,background-color] duration-(--duration-fast) ease-(--ease-out-soft)",
                                      "hover:bg-[#EDEDF0] focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-accent-600 disabled:cursor-wait",
                                      a.is_default && "bg-white shadow-[inset_0_0_0_2px_var(--color-accent-600)] hover:bg-white")}>
                  <span className={cn("grid size-10 shrink-0 place-items-center rounded-full", a.is_default ? "bg-accent-600 text-white" : "bg-white text-accent-600")}>
                    <MapPin className="size-5" aria-hidden />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block type-headline">{labelOf(a)}</span>
                    <span className="block type-caption text-ink-2">{a.one_line}</span>
                  </span>
                  {saving === a.id ? <Spinner className="mt-2.5 size-5" />
                    : a.is_default ? <span className="mt-2 inline-flex items-center gap-1 type-caption font-semibold text-accent-700"><Check className="size-4" aria-hidden />Delivering here</span> : null}
                </button>
              </li>
            ))}
          </ul>
          {!list.length && <p className="type-subhead text-ink-2">No saved address yet. Deliveries go to the {profile?.city} city centre until you add one.</p>}
          <Link href={`/location?mode=add&next=${encodeURIComponent(path)}`} onClick={() => setAddressOpen(false)}
                className="flex items-center gap-2 rounded-card px-fib2 py-3 type-subhead font-semibold text-accent-700 hover:bg-surface">
            <Plus className="size-5" aria-hidden />Add a new address
          </Link>
          {error && <FormNote tone="error">{error}</FormNote>}
        </div>
      </SheetContent>
    </Sheet>
  )
}

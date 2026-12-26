"use client"
/**
 * The header's profile item: the initial avatar and first name, opening a small menu (Profile, Orders, Favourites,
 * Addresses, What the AI did, Log out). A disclosure, not an ARIA menu: a button with aria-expanded that shows a list of ordinary
 * links, so Tab, Enter and screen readers behave as on any link list. Escape or a click outside closes it and
 * focus returns to the button; following a link or logging out closes it too.
 */
import { useEffect, useId, useRef, useState } from "react"
import Link from "next/link"
import { usePathname } from "next/navigation"
import { ChevronDown, Heart, LogOut, MapPin, Package, PlugZap, ScrollText, User } from "lucide-react"
import { firstName as firstNameOf, useSession } from "@/lib/session"
import { cn } from "@/lib/utils"

const LINKS = [
  { href: "/profile", label: "Profile", icon: User },
  { href: "/profile?section=orders", label: "Orders", icon: Package },
  { href: "/profile?section=favourites", label: "Favourites", icon: Heart },
  { href: "/profile?section=addresses", label: "Addresses", icon: MapPin },
  { href: "/profile?section=activity", label: "What the AI did", icon: ScrollText },
  { href: "/profile?section=assistants", label: "Connected apps", icon: PlugZap },
]

export function ProfileMenu({ itemClass, compact = false }: { itemClass: string; compact?: boolean }) {
  const { profile, logout } = useSession()
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const id = useId()
  const path = usePathname()
  const name = firstNameOf(profile) || null

  useEffect(() => {
    if (!open) return
    const onDown = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); button.current?.focus() } }
    document.addEventListener("pointerdown", onDown)
    document.addEventListener("keydown", onKey)
    return () => { document.removeEventListener("pointerdown", onDown); document.removeEventListener("keydown", onKey) }
  }, [open])

  const initial = (name ?? profile?.email ?? "Y").charAt(0).toUpperCase()
  return (
    <div ref={box} className="relative">
      <button ref={button} className={cn(itemClass, compact && "px-1.5")} aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}
              aria-current={path === "/profile" ? "page" : undefined}>
        <span aria-hidden className="grid size-7 shrink-0 place-items-center rounded-full bg-accent-50 text-[13px] font-semibold text-accent-700">{initial}</span>
        {compact ? <span className="sr-only">{name ? `Account, ${name}` : "Account"}</span> : <span className="whitespace-nowrap">{name ?? "Profile"}</span>}
        <ChevronDown aria-hidden className={cn("size-4 shrink-0 text-ink-2 transition-transform duration-(--duration-fast)", open && "rotate-180", compact && "hidden")} />
      </button>
      {open && (
        <div id={id} className="absolute right-0 top-[calc(100%+8px)] z-50 w-56 overflow-hidden rounded-[16px] bg-white py-1.5 shadow-(--shadow-float) ring-1 ring-black/5">
          {profile && (
            <p className="truncate border-b border-hairline px-4 pb-2.5 pt-1.5 type-caption text-ink-2">
              Signed in as <span className="font-semibold text-ink">{profile.name || profile.email}</span>
            </p>
          )}
          <ul className="py-1">
            {LINKS.map(({ href, label, icon: Icon }) => (
              <li key={label}>
                <Link href={href} onClick={() => setOpen(false)}
                      className="flex h-11 items-center gap-3 px-4 text-[15px] font-medium text-ink hover:bg-surface focus-visible:bg-surface">
                  <Icon className="size-[18px] text-ink-2" aria-hidden />{label}
                </Link>
              </li>
            ))}
          </ul>
          <div className="border-t border-hairline pt-1">
            {/* a full page load to the first page: every per-user state (cart, Genie chat, caches) starts clean */}
            <button onClick={() => { void logout().then(() => window.location.replace("/")) }}
                    className="flex h-11 w-full items-center gap-3 px-4 text-left text-[15px] font-medium text-ink hover:bg-surface focus-visible:bg-surface">
              <LogOut className="size-[18px] text-ink-2" aria-hidden />Log out
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

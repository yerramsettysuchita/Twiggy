"use client"
/** In-app notifications, newest first. Each one shows why it was sent; opening the page marks them read. */
import { useEffect, useState } from "react"
import Link from "next/link"
import { Bell, ChevronRight, CloudRain, Package, ShieldAlert, Sparkles, Tag, Users, Wallet } from "lucide-react"
import { EmptyState } from "@/components/ds/empty-state"
import { Skeleton } from "@/components/ds/skeleton"
import { api } from "@/lib/api/client"
import { cn, inr } from "@/lib/utils"

/** An icon per notification family (decoration: the title says what it is). */
function iconFor(type: string) {
  if (type.startsWith("order") || type.includes("delivered") || type.includes("rider")) return Package
  if (type.includes("safety") || type.includes("allerg") || type.includes("security")) return ShieldAlert
  if (type.startsWith("ai_action")) return Sparkles
  if (type.includes("rain")) return CloudRain
  if (type.includes("price")) return Tag
  if (type.includes("budget") || type.includes("refund") || type.includes("payment")) return Wallet
  if (type.includes("group")) return Users
  if (type.includes("summary")) return Sparkles
  return Bell
}

type Note = { id: number; type: string; priority: string; title: string; body: string; deep_link: string | null
  reason: string; created_at: string; read: boolean }

export default function NotificationsPage() {
  const [items, setItems] = useState<Note[] | null>(null)
  useEffect(() => {
    void api.GET("/api/notifications", { params: { query: { limit: 50 } } }).then(({ data }) => {
      setItems((data as { items: Note[] } | undefined)?.items ?? [])
      void api.POST("/api/notifications/read")
    })
  }, [])
  return (
    <div className="page max-w-2xl space-y-fib3 py-fib3 md:py-fib4">
      <header className="flex items-end justify-between gap-2">
        <h1 className="type-title">Notifications</h1>
        <Link href="/profile#notif" className="min-h-11 content-center rounded-full px-2 type-subhead font-semibold text-accent-600 hover:underline">Settings</Link>
      </header>
      {items === null && <Skeleton className="h-24 rounded-card" aria-busy="true" />}
      {items?.length === 0 && (
        <EmptyState art="bell" title="Nothing yet">Order updates and safety alerts will appear here, each with the reason it was sent.</EmptyState>
      )}
      {!!items?.length && (
        <ul className="divide-y divide-hairline overflow-hidden rounded-card bg-white shadow-(--shadow-card)">
          {items.map((n) => {
            const Icon = iconFor(n.type)
            const body = (
              <>
                <span aria-hidden className={cn("grid size-10 shrink-0 place-items-center rounded-full",
                                                n.priority === "essential" ? "bg-ink text-white" : "bg-surface text-ink")}>
                  <Icon className="size-5" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-baseline justify-between gap-2">
                    <span className="type-subhead font-semibold">
                      {!n.read && <span className="mr-1.5 inline-block size-2 -translate-y-px rounded-full bg-accent-600 align-middle" aria-hidden />}
                      {!n.read && <span className="sr-only">Unread: </span>}
                      {inr(n.title)}
                    </span>
                    <time className="num shrink-0 type-caption text-ink-2" dateTime={n.created_at}>
                      {new Date(n.created_at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}
                    </time>
                  </span>
                  <span className="mt-0.5 block type-subhead text-ink">{inr(n.body)}</span>
                  <p className="mt-1 type-caption text-ink-2">Why: {inr(n.reason)}</p>
                </span>
                {n.deep_link && <ChevronRight className="mt-2.5 size-4 shrink-0 text-ink-2" aria-hidden />}
              </>
            )
            const cls = cn("flex gap-fib2 px-fib3 py-fib2", !n.read && "bg-accent-50/60")
            return (
              <li key={n.id}>
                {n.deep_link ? <Link href={n.deep_link} className={cn(cls, "hover:bg-surface")}>{body}</Link> : <div className={cls}>{body}</div>}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

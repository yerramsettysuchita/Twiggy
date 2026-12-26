/**
 * The tracking page's first paint is the route sketch, drawn from the order. The app shell waits for the profile
 * (GET /api/me) before it renders a page, so the order request would only start after that one returns. Instead the
 * shell starts it at once for an /orders/<id> URL (prefetchOrder), and the page takes that same request (takeOrder):
 * two requests side by side instead of one after the other. A taken request is forgotten, so a later visit reads
 * the order fresh; the live stream updates it from there anyway.
 */
import { api } from "@/lib/api/client"

const fetchOrder = (id: string) => api.GET("/api/orders/{order_id}", { params: { path: { order_id: id } } })
const pending = new Map<string, ReturnType<typeof fetchOrder>>()

export function prefetchOrder(path: string) {
  const id = /^\/orders\/([^/]+)\/?$/.exec(path)?.[1]
  if (id && !pending.has(decodeURIComponent(id))) pending.set(decodeURIComponent(id), fetchOrder(decodeURIComponent(id)))
}

export function takeOrder(id: string) {
  const p = pending.get(id) ?? fetchOrder(id)
  pending.delete(id)
  return p
}

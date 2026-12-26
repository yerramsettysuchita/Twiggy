// Twiggy service worker. Small on purpose:
// - pages: network first; with no network, a redirect to the precached /offline.html (never a stale menu or price);
// - food photos and icons: cache first (they never change for a given file name);
// - API calls (menus, carts, orders, Genie): never cached, always live.
const VERSION = "twiggy-v4" // v4: the Phase 4 offline page
const PRECACHE = ["/offline.html", "/icons/icon-192.png", "/icons/icon-512.png"]

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(VERSION).then((c) => c.addAll(PRECACHE)).then(() => self.skipWaiting()))
})

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener("fetch", (event) => {
  const req = event.request
  if (req.method !== "GET") return
  const url = new URL(req.url)
  if (url.origin !== self.location.origin) return // the API and Unsplash photos go straight to the network
  if (req.mode === "navigate") {
    // Offline: send the browser TO /offline.html (remembering where it was going). A static file, because a
    // Next page needs its script chunks from the network, and served at its own URL so no router gets involved.
    event.respondWith(fetch(req).catch(() =>
      url.pathname === "/offline.html"
        ? caches.match("/offline.html", { ignoreSearch: true })
        : Response.redirect(`/offline.html?from=${encodeURIComponent(url.pathname + url.search)}`, 302)))
    return
  }
  if (url.pathname.startsWith("/food/") || url.pathname.startsWith("/icons/")) {
    event.respondWith(
      caches.match(req).then((hit) => hit || fetch(req).then((res) => {
        if (res.ok) {
          const copy = res.clone()
          caches.open(VERSION).then((c) => c.put(req, copy))
        }
        return res
      })),
    )
  }
})

self.addEventListener("push", (event) => {
  const data = event.data ? event.data.json() : {}
  event.waitUntil(self.registration.showNotification(data.title || "Twiggy", {
    body: data.body || "", icon: "/icons/icon-192.png", data: { url: data.url || "/" },
  }))
})

self.addEventListener("notificationclick", (event) => {
  event.notification.close()
  event.waitUntil(self.clients.openWindow(event.notification.data?.url || "/"))
})

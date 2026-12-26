"use client"
/**
 * PWA: registers the service worker (production builds only, so dev never serves stale code) and keeps the
 * browser's install offer. Nothing floats over the page: the header shows an install button while the offer
 * exists, and the profile page explains installing (including iPhone, which has no install offer: Share, then
 * "Add to Home Screen").
 */
import { useEffect, useSyncExternalStore } from "react"
import { Download, Share } from "lucide-react"
import { Button } from "@/components/ui/button"

type InstallEvent = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: string }> }

// one small store shared by the header and the profile page
let offer: InstallEvent | null = null
const listeners = new Set<() => void>()
const emit = () => listeners.forEach((l) => l())
const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => listeners.delete(l)
}

export function Pwa() {
  useEffect(() => {
    if (process.env.NODE_ENV === "production" && "serviceWorker" in navigator) {
      void navigator.serviceWorker.register("/sw.js")
    }
    const onPrompt = (e: Event) => {
      e.preventDefault()
      offer = e as InstallEvent
      emit()
    }
    const onInstalled = () => {
      offer = null
      emit()
    }
    window.addEventListener("beforeinstallprompt", onPrompt)
    window.addEventListener("appinstalled", onInstalled)
    return () => {
      window.removeEventListener("beforeinstallprompt", onPrompt)
      window.removeEventListener("appinstalled", onInstalled)
    }
  }, [])
  return null
}

export function useInstall() {
  const canInstall = useSyncExternalStore(subscribe, () => offer !== null, () => false)
  const install = async () => {
    if (!offer) return
    await offer.prompt()
    offer = null
    emit()
  }
  return { canInstall, install }
}

const isIos = () => typeof navigator !== "undefined" && /iphone|ipad|ipod/i.test(navigator.userAgent)
const isStandalone = () => typeof window !== "undefined" && window.matchMedia("(display-mode: standalone)").matches

/** Install now (when the browser offers it), or how to install on this device. Also on the landing page. */
export function InstallHint() {
  const { canInstall, install } = useInstall()
  const ios = useSyncExternalStore(subscribe, isIos, () => false)
  const standalone = useSyncExternalStore(subscribe, isStandalone, () => false)
  return (
    <>
      {standalone ? (
        <p className="type-subhead text-ink-2">You are using the installed app.</p>
      ) : canInstall ? (
        <>
          <p className="type-subhead text-ink-2">Install Twiggy for a full-screen app with order updates as notifications.</p>
          <Button className="h-11" onClick={install}><Download className="size-4" aria-hidden />Install app</Button>
        </>
      ) : ios ? (
        <p className="flex items-start gap-2 type-subhead text-ink-2">
          <Share className="mt-0.5 size-4 shrink-0" aria-hidden />On iPhone: tap Share, then &ldquo;Add to Home Screen&rdquo;.
        </p>
      ) : (
        <p className="type-subhead text-ink-2">To install, use your browser&rsquo;s menu, then &ldquo;Install app&rdquo; or &ldquo;Add to Home screen&rdquo;.</p>
      )}
    </>
  )
}

"use client"
import { Suspense } from "react"
import { CartProvider } from "@/lib/cart"
import { SessionProvider } from "@/lib/session"
import { UiProvider } from "@/lib/ui-state"
import { AppShell, ShellSkeleton } from "@/components/twiggy/app-shell"
import { Pwa } from "@/components/twiggy/pwa"
import { ToastProvider } from "@/components/ds/toast"

/** Everything below depends on the browser (the token in localStorage, the URL), so it renders on the client;
 * the Suspense boundary lets Next prerender the skeleton and stream the rest. */
export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <SessionProvider>
      <CartProvider>
        <UiProvider>
          <ToastProvider>
            <Suspense fallback={<ShellSkeleton />}>
              <AppShell>{children}</AppShell>
            </Suspense>
            <Pwa />
          </ToastProvider>
        </UiProvider>
      </CartProvider>
    </SessionProvider>
  )
}

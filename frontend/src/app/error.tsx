"use client"
/**
 * A page crashed while rendering. Nothing about an order is decided in the browser, so the honest message is that
 * the cart and orders are safe on the server. "Try again" re-renders the page; the reference helps find the log.
 */
import { useEffect } from "react"
import Link from "next/link"
import { Button } from "@/components/ds/button"
import { Spot } from "@/components/ds/empty-state"

export default function ErrorPage({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error(error) // the browser console only: no message or stack is sent anywhere
  }, [error])
  return (
    <div className="page flex min-h-[70dvh] flex-col items-center justify-center py-fib5 text-center">
      <Spot art="spill" className="h-36 w-auto" />
      <div aria-hidden className="kolam-divider mt-fib2 w-36" />
      <h1 className="mt-fib3 type-title">Something went wrong</h1>
      <p className="mt-fib2 max-w-md type-body text-ink-2">
        This page could not load. Your cart and orders are kept on the server, so nothing was changed or placed.
      </p>
      <div className="mt-fib4 flex flex-wrap justify-center gap-fib1">
        <Button size="lg" onClick={reset}>Try again</Button>
        <Button size="lg" variant="secondary" nativeButton={false} render={<Link href="/" />}>Go home</Button>
      </div>
      {error.digest && <p className="num mt-fib3 type-caption text-ink-2">Reference {error.digest}</p>}
    </div>
  )
}

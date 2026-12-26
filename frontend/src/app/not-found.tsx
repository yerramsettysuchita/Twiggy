/**
 * 404: said plainly, with the two ways forward. Rendered inside the app shell for a signed-in user (the header
 * already shows the wordmark, so this one hides itself under #main) and on its own for a first visitor.
 */
import type { Metadata } from "next"
import Link from "next/link"
import { Wordmark } from "@/components/brand/logo"
import { Button } from "@/components/ds/button"
import { Spot } from "@/components/ds/empty-state"

export const metadata: Metadata = { title: "Page not found" }

export default function NotFound() {
  return (
    <div className="page flex min-h-[70dvh] flex-col items-center justify-center py-fib5 text-center">
      <Link href="/" aria-label="Twiggy home" className="mb-fib4 rounded-md [#main_&]:hidden">
        <Wordmark className="h-8 w-auto" title="Twiggy" />
      </Link>
      <Spot art="plate" className="h-36 w-auto" />
      <div aria-hidden className="kolam-divider mt-fib2 w-36" />
      <p className="num mt-fib3 type-eyebrow text-accent-700">Error 404</p>
      <h1 className="mt-2 type-title">This page is not on the menu</h1>
      <p className="mt-fib2 max-w-md type-body text-ink-2">
        The link may be old or mistyped. Restaurants, dishes and your orders are all still here.
      </p>
      <div className="mt-fib4 flex flex-wrap justify-center gap-fib1">
        <Button size="lg" nativeButton={false} render={<Link href="/" />}>Go home</Button>
        <Button size="lg" variant="secondary" nativeButton={false} render={<Link href="/restaurants" />}>Browse restaurants</Button>
      </div>
    </div>
  )
}

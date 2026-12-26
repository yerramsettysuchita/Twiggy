"use client"
/**
 * /cart: the same one-tap checkout as the cart sheet (components/twiggy/cart-sheet.tsx), as a page: the bill on the
 * cart, one "Place order and pay ₹X" button that approves exactly that bill, then "Order placed" and tracking.
 */
import { useRouter } from "next/navigation"
import { CartBody, CartFooter, useCheckout } from "@/components/twiggy/cart-sheet"

export default function CartPage() {
  const c = useCheckout()
  const router = useRouter()
  const count = c.items.reduce((n, i) => n + i.quantity, 0)
  return (
    <div className="page max-w-2xl space-y-fib3 py-fib3 md:py-fib4">
      <header>
        <h1 className="type-title">{c.order ? "Order placed" : "Your cart"}</h1>
        {!c.order && c.cart?.restaurant_name && (
          <p className="type-subhead text-ink-2">{c.cart.restaurant_name} · {count} item{count === 1 ? "" : "s"}</p>
        )}
      </header>
      <CartBody c={c} onTrack={() => c.order && router.push(`/orders/${c.order.order_id}`)} />
      <div className="sticky bottom-[4.5rem] z-10 rounded-[20px] bg-white/95 p-fib2 shadow-(--shadow-float) backdrop-blur empty:hidden sm:bottom-4">
        <CartFooter c={c} />
      </div>
    </div>
  )
}

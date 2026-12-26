"use client"
/**
 * One cart, shared by the storefront and Genie. The server is the only source of truth: every change goes
 * through the commerce API (the same guardrails as MCP), and Genie's cart tools trigger refresh().
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react"
import { api, errorOf, type Cart } from "./api/client"
import { useSession } from "./session"

type CartCtx = {
  cart: Cart | null
  open: boolean
  setOpen: (v: boolean) => void
  refresh: () => Promise<void>
  add: (dishId: string, quantity?: number, replace?: boolean, opts?: ItemOptions) => Promise<{ error?: string; code?: string }>
  setQty: (dishId: string, quantity: number) => Promise<string | null>
  /** The spice request and cooking note of a dish in the cart (requests to the kitchen; never change safety). */
  setOptions: (dishId: string, opts: ItemOptions) => Promise<string | null>
  clear: () => Promise<void>
  pulse: number
}
const Ctx = createContext<CartCtx | null>(null)
export type SpicePref = "milder" | "as_made" | "spicier"
export type ItemOptions = { spice_pref?: SpicePref | null; cooking_note?: string | null }

export function CartProvider({ children }: { children: React.ReactNode }) {
  const { profile, stage } = useSession()
  const [cart, setCart] = useState<Cart | null>(null)
  const [open, setOpen] = useState(false)
  const [pulse, setPulse] = useState(0) // bumps on every change, so the cart bar can animate

  const refresh = useCallback(async () => {
    if (!profile || stage !== "ready") { // the server refuses carts until verified and onboarded
      setCart(null)
      return
    }
    const { data } = await api.GET("/api/cart")
    if (data) {
      setCart(data)
      setPulse((p) => p + 1)
    }
  }, [profile, stage])

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- reload the cart when the user changes
    void refresh()
  }, [refresh])

  const value = useMemo<CartCtx>(
    () => ({
      cart,
      open,
      setOpen,
      refresh,
      pulse,
      add: async (dishId, quantity = 1, replace = false, opts) => {
        const { data, error } = await api.POST("/api/cart/items", {
          body: { dish_id: dishId, quantity, replace_cart: replace, ...(opts ?? {}) },
        })
        if (!data) {
          const e = errorOf(error)
          return { error: e.message, code: e.code }
        }
        setCart(data)
        setPulse((p) => p + 1)
        return {}
      },
      setQty: async (dishId, quantity) => {
        const { data, error } = await api.PATCH("/api/cart/items/{dish_id}", {
          params: { path: { dish_id: dishId } },
          body: { quantity },
        })
        if (!data) return errorOf(error).message
        setCart(data)
        setPulse((p) => p + 1)
        return null
      },
      setOptions: async (dishId, opts) => {
        const { data, error } = await api.PUT("/api/cart/items/{dish_id}/options", {
          params: { path: { dish_id: dishId } },
          body: { spice_pref: opts.spice_pref ?? null, cooking_note: opts.cooking_note ?? null },
        })
        if (!data) return errorOf(error).message
        setCart(data)
        setPulse((p) => p + 1)
        return null
      },
      clear: async () => {
        const { data } = await api.DELETE("/api/cart")
        if (data) setCart(data)
      },
    }),
    [cart, open, refresh, pulse],
  )
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useCart() {
  const c = useContext(Ctx)
  if (!c) throw new Error("useCart outside CartProvider")
  return c
}

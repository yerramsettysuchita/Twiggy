"use client"
/**
 * Which cuisines can be ordered in the user's city right now (GET /api/cuisines): open restaurants, and how many
 * of them have a dish safe for this user. Cuisine buttons use it so that none leads to an empty page.
 */
import { useEffect, useState } from "react"
import { api } from "./api/client"
import { useSession } from "./session"

import { CUISINES } from "./cuisine-list"

export { CUISINES }

export type CuisineState = { cuisine: string; open: number; safe: number }

/** null while loading; then every known cuisine with its counts (0 when the city has none). */
export function useCityCuisines(): CuisineState[] | null {
  const { profile } = useSession()
  const [rows, setRows] = useState<CuisineState[] | null>(null)
  useEffect(() => {
    let live = true
    void api.GET("/api/cuisines").then(({ data }) => {
      if (!live || !data) return
      const by = new Map(data.map((c) => [c.cuisine, c]))
      setRows(CUISINES.map((c) => ({ cuisine: c, open: by.get(c)?.open_restaurants ?? 0, safe: by.get(c)?.safe_open_restaurants ?? 0 }))
        .sort((a, b) => Number(b.safe > 0) - Number(a.safe > 0)))
    })
    return () => { live = false }
  }, [profile?.city, profile?.diet, profile?.allergens])
  return rows
}

/** Why a cuisine button is disabled, in plain words. */
export function cuisineUnavailable(c: CuisineState, city: string): string | null {
  if (c.open === 0) return `None open in ${city}`
  if (c.safe === 0) return "None safe for you"
  return null
}

"use client"
/**
 * Which restaurant card the user just tapped, so only that card's photo carries the shared-element name
 * ("rc-photo-<id>") that morphs into the restaurant page banner. Two elements with the same view-transition name
 * on one page make the browser skip the transition, and the same restaurant can sit in two home rails at once.
 * Kept after navigation, so the page's back link morphs the banner back into the same card.
 * The card also hands over the photo it showed (already chosen safe for this user), so the banner starts with the
 * same picture before the menu has loaded.
 */
import { useSyncExternalStore } from "react"
import type { Featured } from "./images"

let active: string | null = null
let handed: Featured | null = null
const listeners = new Set<() => void>()

export function setMorphTarget(id: string, pick?: Featured) {
  active = id
  handed = pick ?? null
  listeners.forEach((l) => l())
}

/** The photo the tapped card showed, if `id` is the card that was tapped (read once when the page opens). */
export const handedPick = (id: string): Featured | null => (active === id ? handed : null)

export function useMorphTarget(): string | null {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => active,
    () => null,
  )
}

export const morphName = (restaurantId: string) => `rc-photo-${restaurantId}`

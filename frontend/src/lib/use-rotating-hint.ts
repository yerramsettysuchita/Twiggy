"use client"
/**
 * Batch G "rotating search hints": the search box's placeholder cycles through real example searches every 3 s.
 * It stays on the first hint for reduced-motion users, and pauses while the box has focus or text, so it never
 * changes under someone's eyes while they type. Placeholders are not announced, so screen readers are not disturbed.
 */
import { useEffect, useState } from "react"

export function useRotatingHint(hints: readonly string[], paused: boolean, ms = 3000): string {
  const [i, setI] = useState(0)
  useEffect(() => {
    if (paused || hints.length < 2) return
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return
    const id = window.setInterval(() => setI((n) => (n + 1) % hints.length), ms)
    return () => window.clearInterval(id)
  }, [paused, hints.length, ms])
  return hints[i % hints.length]
}

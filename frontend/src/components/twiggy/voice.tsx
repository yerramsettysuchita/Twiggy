"use client"
/**
 * D4 Hinglish voice for Genie, with the browser's own Web Speech API (no server, no key, no cost):
 * - Speech to text: SpeechRecognition with lang "en-IN", which writes Hinglish in Roman script ("kuch spicy
 *   chahiye"), the form Genie's rules read. hi-IN would return Devanagari, which the rules do not read, so it is not used.
 * - Text to speech: speechSynthesis reads Genie's reply back after a spoken request, and reads the cart back
 *   (items, total, "say haan or yes") when a bill is waiting.
 * - A spoken yes is only sent when a bill is waiting for it (isBareYes + the panel's own check). Even then the
 *   decision stays on the server: the confirmation gate (backend/app/agent/genie.py) places an order only for a
 *   previewed, unchanged cart, exactly as for a typed yes.
 * Browsers without SpeechRecognition (Firefox, some in-app browsers) simply get no mic button.
 */
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react"

type Recognition = {
  lang: string
  interimResults: boolean
  continuous: boolean
  maxAlternatives: number
  onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null
  onerror: ((e: { error: string }) => void) | null
  onend: (() => void) | null
  start: () => void
  stop: () => void
  abort: () => void
}
type RecognitionCtor = new () => Recognition

function recognitionCtor(): RecognitionCtor | null {
  if (typeof window === "undefined") return null
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null
}

/** A bare spoken yes ("haan", "haan ji", "yes please"): the same words the server's rules accept as consent. */
export function isBareYes(text: string): boolean {
  const t = text.toLowerCase().replace(/[.!,?]/g, " ").replace(/\s+/g, " ").trim()
  return /^(yes|yeah|yep|yup|haan|han|haa|ha|haanji|haan ji|ji haan|confirm|place it)( (please|ji|bhai|place it|kar do|confirm))*$/.test(t)
}

const MESSAGES: Record<string, string> = {
  "not-allowed": "The microphone is blocked for this site. Allow it in the browser's site settings, or type instead.",
  "service-not-allowed": "This browser does not allow speech input here. Type instead.",
  "no-speech": "I did not hear anything. Tap the mic and try again.",
  "audio-capture": "No microphone was found. Type instead.",
  network: "Speech input needs the internet in this browser. Type instead.",
}

const noSubscribe = () => () => {}

/** Speech to text: one utterance per tap. Interim words show while you speak; the final text is handed over once. */
export function useSpeechInput(onFinal: (text: string) => void) {
  // false on the server and in the first client render, then the browser's real answer (no hydration mismatch)
  const supported = useSyncExternalStore(noSubscribe, () => !!recognitionCtor(), () => false)
  const [listening, setListening] = useState(false)
  const [interim, setInterim] = useState("")
  const [error, setError] = useState<string | null>(null)
  const rec = useRef<Recognition | null>(null)
  const final = useRef(onFinal)
  useEffect(() => { final.current = onFinal }, [onFinal])
  useEffect(() => () => rec.current?.abort(), [])

  const stop = useCallback(() => rec.current?.stop(), [])
  const start = useCallback(() => {
    const Ctor = recognitionCtor()
    if (!Ctor) return
    rec.current?.abort()
    stopSpeaking()  // never listen to our own voice
    const r = new Ctor()
    r.lang = "en-IN"
    r.interimResults = true
    r.continuous = false
    r.maxAlternatives = 1
    let heard = ""
    r.onresult = (e) => {
      let live = ""
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i]
        if (res.isFinal) heard += res[0].transcript
        else live += res[0].transcript
      }
      setInterim((heard + live).trim())
    }
    r.onerror = (e) => { if (e.error !== "aborted") setError(MESSAGES[e.error] ?? "Speech input stopped. Type instead.") }
    r.onend = () => {
      setListening(false)
      setInterim("")
      if (heard.trim()) final.current(heard.trim())
    }
    rec.current = r
    setError(null)
    setInterim("")
    setListening(true)
    try { r.start() } catch { setListening(false) }
  }, [])

  return { supported, listening, interim, error, start, stop }
}

/** Read text aloud in Indian English ("₹" is read as rupees). Cancels anything still being read. */
export function speak(text: string) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return
  const said = text.replace(/₹\s?([\d,]+)/g, "$1 rupees").replace(/Rs\.?\s?([\d,]+)/g, "$1 rupees").replace(/\s+/g, " ").trim()
  if (!said) return
  window.speechSynthesis.cancel()
  const u = new SpeechSynthesisUtterance(said)
  u.lang = "en-IN"
  u.rate = 1
  window.speechSynthesis.speak(u)
}

export function stopSpeaking() {
  if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel()
}

/** The cart read back: restaurant, each line, the final total, and what to say next. Hinglish when the chat is. */
export function readBack(p: { restaurant_name: string; items: { name: string; quantity: number }[]; total: number; needs_ack: boolean },
                         hinglish: boolean): string {
  const lines = p.items.map((i) => `${i.quantity} ${i.name}`).join(", ")
  const total = Math.round(p.total)
  if (hinglish) {
    return `Aapka cart, ${p.restaurant_name} se: ${lines}. Total ${total} rupaye, food, delivery aur GST milake. `
      + (p.needs_ack ? "Ye bada amount hai, isliye main ek baar aur poochhunga. " : "")
      + "Place karne ke liye haan bolein, ya batayein kya badlein."
  }
  return `Your cart from ${p.restaurant_name}: ${lines}. Total ${total} rupees, with food, delivery and GST. `
    + (p.needs_ack ? "It is a large amount, so I will ask once more. " : "")
    + "Say yes or haan to place it, or tell me what to change."
}

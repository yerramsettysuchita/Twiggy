/**
 * The onboarding answers (diet, allergies, city) before there is an account to keep them.
 *
 * The first screen asks them before sign up or log in, so they wait in this browser's localStorage (not
 * sessionStorage: a magic link may open in a new tab). Then:
 *   - sign up sends them with the new account;
 *   - log in compares them with the account's saved Food Safety Passport. Equal: nothing to ask. Different: the
 *     /passport screen asks "Keep my saved passport" or "Use these new answers". Never overwritten silently.
 * Cleared as soon as the account holds a decision.
 */
import type { Profile } from "./api/client"

export type Answers = { diet: Profile["diet"]; allergens: string[]; city: string }

const KEY = "twiggy.answers"

export function readAnswers(): Answers | null {
  try {
    const raw = localStorage.getItem(KEY)
    if (!raw) return null
    const a = JSON.parse(raw) as Answers
    return a && typeof a.diet === "string" && Array.isArray(a.allergens) && typeof a.city === "string" ? a : null
  } catch {
    return null // storage blocked or a damaged value: as if nothing was answered
  }
}

export function saveAnswers(a: Answers) {
  try { localStorage.setItem(KEY, JSON.stringify(a)) } catch { /* storage blocked: sign up still works */ }
}

export function clearAnswers() {
  try { localStorage.removeItem(KEY) } catch { /* nothing to clear */ }
}

const same = (a: string[], b: string[]) => a.length === b.length && [...a].sort().join() === [...b].sort().join()

/** Which answers differ from the saved passport (empty: nothing to ask). */
export function differences(p: Profile, a: Answers): ("diet" | "allergens" | "city")[] {
  const out: ("diet" | "allergens" | "city")[] = []
  if (p.diet !== a.diet) out.push("diet")
  if (!same(p.allergens, a.allergens)) out.push("allergens")
  if (p.city !== a.city) out.push("city")
  return out
}

const ALLERGY_WORDS: Record<string, string> = {
  peanut: "peanuts", tree_nut: "tree nuts", dairy: "dairy", gluten: "gluten", soy: "soy", egg: "egg", shellfish: "shellfish", fish: "fish",
}
const DIET_WORDS: Record<string, string> = { veg: "veg", jain: "Jain", eggetarian: "eggetarian" }

/** "veg, no peanuts": what a page's dishes were checked for, in words; "" for non-veg with no allergies. */
export function safetySummary(diet?: string, allergens: string[] = []) {
  return [DIET_WORDS[diet ?? ""], ...allergens.map((a) => `no ${ALLERGY_WORDS[a] ?? a.replace("_", " ")}`)].filter(Boolean).join(", ")
}

/** "Checked for veg, no peanuts": the one line that says what every card on a page has been checked for. */
export function safetyLine(diet?: string, allergens: string[] = []) {
  const s = safetySummary(diet, allergens)
  return s ? `Checked for ${s}` : "Every dish checked against your profile"
}

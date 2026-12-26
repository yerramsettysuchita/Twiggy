"use client"
/**
 * /passport: after a log in, when the answers given on the first screen differ from the account's saved Food
 * Safety Passport. Nothing is overwritten silently: the two are shown side by side and the person chooses.
 * "Keep my saved passport" drops the new answers; "Use these new answers" saves them (PATCH /api/me), and a new
 * city then asks for a delivery address there if none is saved.
 */
import { useState } from "react"
import { Button } from "@/components/ds/button"
import { FormNote } from "@/components/ds/field"
import { ALLERGENS, DIETS } from "@/lib/api/client"
import { differences } from "@/lib/passport"
import { useSession } from "@/lib/session"
import { cn } from "@/lib/utils"
import { EntryLayout, EntryTitle, entryLink } from "./entry-layout"

const dietLabel = (d: string) => DIETS.find((x) => x.value === d)?.label ?? d
const allergyLabel = (xs: string[]) => xs.length ? xs.map((a) => ALLERGENS.find((x) => x.value === a)?.label ?? a).join(", ") : "None"

export function PassportChoice() {
  const { profile, answers, stage, resolve, logout } = useSession()
  const [busy, setBusy] = useState<"saved" | "new" | null>(null)
  const [error, setError] = useState<string | null>(null)
  if (stage !== "conflict" || !profile || !answers) return <main className="min-h-dvh bg-white" aria-busy="true" aria-label="Loading" />
  const changed = new Set(differences(profile, answers))
  const rows: { key: "diet" | "allergens" | "city"; label: string; saved: string; fresh: string }[] = [
    { key: "diet", label: "Diet", saved: dietLabel(profile.diet), fresh: dietLabel(answers.diet) },
    { key: "allergens", label: "Allergies", saved: allergyLabel(profile.allergens), fresh: allergyLabel(answers.allergens) },
    { key: "city", label: "City", saved: profile.city, fresh: answers.city },
  ]

  async function choose(choice: "saved" | "new") {
    setBusy(choice)
    setError(null)
    const err = await resolve(choice)
    setBusy(null)
    if (err) setError(err)
    // AppShell moves on: Home, or the delivery address step for a new city
  }

  return (
    <EntryLayout below={<>Signed in as {profile.email}. <button type="button" onClick={() => void logout()} className={entryLink}>Not you? Log out</button></>}>
      <EntryTitle title="Which passport should we use?"
                  lead="Your account already has a Food Safety Passport, and it differs from the answers you just gave. Nothing changes until you choose." />
      <table className="w-full table-fixed text-left type-subhead">
        <caption className="sr-only">Saved passport and new answers</caption>
        <thead>
          <tr className="type-caption text-ink-2">
            <th scope="col" className="w-[26%] pb-2 font-semibold"><span className="sr-only">Item</span></th>
            <th scope="col" className="pb-2 font-semibold">Saved passport</th>
            <th scope="col" className="pb-2 font-semibold">New answers</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-hairline">
          {rows.map((r) => (
            <tr key={r.key}>
              <th scope="row" className="py-3 pr-2 font-semibold">{r.label}</th>
              <td className="py-3 pr-2">{r.saved}</td>
              <td className={cn("py-3", changed.has(r.key) && "font-semibold text-accent-700")}>
                {r.fresh}{changed.has(r.key) && <span className="sr-only"> (different)</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {error && <FormNote tone="error" className="mt-fib2">{error}</FormNote>}
      <div className="mt-fib3 grid gap-2 sm:grid-cols-2">
        <Button size="lg" variant="secondary" loading={busy === "saved"} disabled={!!busy} onClick={() => choose("saved")}>Keep my saved passport</Button>
        <Button size="lg" loading={busy === "new"} disabled={!!busy} onClick={() => choose("new")}>Use these new answers</Button>
      </div>
      <p className="mt-fib2 type-caption text-ink-2">Either way, every menu, Genie and every connected app follow the passport you keep. You can edit it any time in your profile.</p>
    </EntryLayout>
  )
}

"use client"
/**
 * Who is browsing. Nobody uses the store without an account (there is no anonymous mode).
 *
 * The entry runs: the 3 onboarding questions (held in this browser, lib/passport.ts) -> sign up or log in -> the
 * email code -> the exact delivery address -> Home. The session's stage is computed from the profile the API
 * returns and the held answers (never stored on its own):
 *   anon     no account in this browser (the onboarding questions, then sign up or log in)
 *   verify   signed up, the 6 digit email code not entered yet
 *   phone    no mobile number on the account yet (accounts from before 25 Dec): add one, verify it if texting works
 *   onboard  an account that signed up without answers and has none held here: the questions, signed in
 *   conflict logged in with held answers that differ from the saved Food Safety Passport: ask which to keep
 *   locate   no saved delivery address in the account's city yet: the location and address step
 *   ready    the storefront, cart, orders and Genie
 * The server enforces its own part (require_scopes in backend/app/api/deps.py answers 403 EMAIL_NOT_VERIFIED or
 * PROFILE_INCOMPLETE), so this is only where the browser decides which screen to show.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react"
import { api, errorOf, getToken, setToken, type Profile } from "./api/client"
import { type Answers, clearAnswers, differences, readAnswers, saveAnswers } from "./passport"

export type Stage = "anon" | "verify" | "phone" | "onboard" | "conflict" | "locate" | "ready"

export function stageOf(p: Profile | null, held: Answers | null): Stage {
  if (!p) return "anon"
  if (!p.is_eval && !p.email_verified) return "verify"
  if (!p.is_eval && !p.phone) return "phone"  // accounts made before phones were asked add one at this login
  if (!p.onboarded) return "onboard"
  if (held && differences(p, held).length) return "conflict"
  if (!p.is_eval && !(p.addresses ?? []).some((a) => a.city === p.city && a.is_default)) return "locate"
  return "ready"
}

type Session = {
  profile: Profile | null
  stage: Stage
  loading: boolean
  /** The onboarding answers held in this browser until an account keeps them. */
  answers: Answers | null
  setAnswers: (a: Answers) => void
  /** "saved": keep the account's passport; "new": save the held answers to it. Either way the held copy goes. */
  resolve: (choice: "saved" | "new") => Promise<string | null>
  refresh: () => Promise<void>
  login: (email: string, password: string) => Promise<string | null>
  signup: (body: { email: string; password: string; name: string; phone: string }) => Promise<string | null>
  logout: () => Promise<void>
  /** Sign in with a token from an email code or a magic link. */
  adopt: (token: string) => Promise<void>
  update: (patch: Record<string, unknown>) => Promise<string | null>
}

const Ctx = createContext<Session | null>(null)

/** The before-first-paint hint in layout.tsx (html.tw-session) follows the token. */
function hint(on: boolean) {
  document.documentElement.classList.toggle("tw-session", on)
}

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [profile, setProfile] = useState<Profile | null>(null)
  const [answers, setHeld] = useState<Answers | null>(null)
  const [loading, setLoading] = useState(true)

  const refresh = useCallback(async () => {
    if (!getToken()) {
      setProfile(null)
      setLoading(false)
      return
    }
    const { data, response } = await api.GET("/api/me")
    if (response.status === 401) { // expired or revoked: signed out
      setToken(null)
      hint(false)
    }
    setProfile(data ?? null)
    setLoading(false)
  }, [])

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- read the held answers and the profile once on mount
    setHeld(readAnswers())
    void refresh()
  }, [refresh])

  const patch = useCallback(async (body: Record<string, unknown>) => {
    const { data, error } = await api.PATCH("/api/me", { body: body as never })
    if (!data) return errorOf(error).message
    setProfile(data)
    return null
  }, [])

  // the held answers reach the account: an account without a passport takes them at once; an equal one needs no
  // question; a different one waits for the /passport choice (stage "conflict")
  useEffect(() => {
    if (!profile || !answers || (!profile.is_eval && !profile.email_verified)) return
    if (!profile.onboarded) {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- the profile changes after the server answers
      void patch({ ...answers, onboarded: true }).then((err) => {
        if (!err) { clearAnswers(); setHeld(null) }
      })
    } else if (!differences(profile, answers).length) {
      clearAnswers()
      setHeld(null) // the account already holds these answers
    }
  }, [profile, answers, patch])

  const withToken = useCallback(
    async (call: () => Promise<{ data?: { token: string }; error?: unknown }>) => {
      const { data, error } = await call()
      if (!data) return errorOf(error).message
      setToken(data.token)
      hint(true)
      await refresh()
      return null
    },
    [refresh],
  )

  const value = useMemo<Session>(
    () => ({
      profile,
      stage: stageOf(profile, answers),
      loading,
      answers,
      setAnswers: (a) => { saveAnswers(a); setHeld(a) },
      resolve: async (choice) => {
        if (choice === "new" && answers) {
          const err = await patch({ diet: answers.diet, allergens: answers.allergens, city: answers.city })
          if (err) return err
        }
        clearAnswers()
        setHeld(null)
        return null
      },
      refresh,
      login: (email, password) => withToken(() => api.POST("/api/auth/login", { body: { email, password } })),
      // the held answers go with the new account, so it starts with its passport (the email code comes next)
      signup: (body) => withToken(() => api.POST("/api/auth/signup", { body: { ...body, ...(answers ?? {}) } as never })),
      adopt: async (token) => {
        setToken(token)
        hint(true)
        await refresh()
      },
      logout: async () => {
        // the server revokes the token, so a copy of it stops working too; the browser forgets it either way
        if (getToken()) await api.POST("/api/auth/logout").catch(() => undefined)
        setToken(null)
        hint(false)
        setProfile(null)
      },
      update: patch,
    }),
    [profile, answers, loading, refresh, withToken, patch],
  )
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useSession() {
  const s = useContext(Ctx)
  if (!s) throw new Error("useSession outside SessionProvider")
  return s
}

/** The first name, for the header and greetings ("" when the account has no name). */
export function firstName(p: Profile | null): string {
  return (p?.name ?? "").trim().split(/\s+/)[0] ?? ""
}

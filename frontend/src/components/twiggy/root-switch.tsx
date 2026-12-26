"use client"
/**
 * "/" is two pages: the onboarding questions for signed-out visitors and Home for a ready account (AppShell sends
 * any other stage on to its step). The questions are prerendered, so they are a new visitor's first paint; a
 * returning visitor (html.tw-session, set before first paint from the saved token) sees the home skeleton with the
 * hero poster instead, until the profile arrives.
 */
import { useSession } from "@/lib/session"
import { ShellSkeleton } from "./app-shell"
import { Home } from "./home"

export function RootSwitch({ first }: { first: React.ReactNode }) {
  const { stage, loading } = useSession()
  if (stage === "ready") return <Home />
  if (loading) {
    return <>
      <div className="[.tw-session_&]:hidden">{first}</div>
      <div className="hidden [.tw-session_&]:block"><ShellSkeleton home /></div>
    </>
  }
  return <>{first}</>
}

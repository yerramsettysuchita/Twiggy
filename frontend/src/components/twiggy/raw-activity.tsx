"use client"
/** The developer page's raw activity log (owner audit P0.7): every event with its tool name, arguments and
 * confirmation id, for checking what an MCP client or Genie did. Signed-in users only; the profile shows plain words. */
import Link from "next/link"
import { useSession } from "@/lib/session"
import { ActivityLog } from "./activity-log"

export function RawActivity() {
  const { profile, stage } = useSession()
  if (!profile || stage !== "ready")
    return <p className="type-subhead text-ink-2"><Link href="/login" className="font-medium text-accent-700 underline-offset-4 hover:underline">Sign in</Link> to see your own raw log here.</p>
  return <ActivityLog raw />
}

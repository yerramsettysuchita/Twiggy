"use client"
import { use } from "react"
import { GroupRoom } from "@/components/twiggy/group-room"

/** /group/<code>: open to anyone with the link (members need no account); the room itself checks who may see what. */
export default function GroupPage({ params }: { params: Promise<{ code: string }> }) {
  const { code } = use(params)
  return <GroupRoom code={code} />
}

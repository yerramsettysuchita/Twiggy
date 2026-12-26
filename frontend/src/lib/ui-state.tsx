"use client"
/** Small shared UI state: is the Genie panel open (desktop: the 38.2 % column; mobile: full screen). */
import { createContext, useContext, useMemo, useState } from "react"

type UiState = { genieOpen: boolean; setGenieOpen: (v: boolean) => void; addressOpen: boolean; setAddressOpen: (v: boolean) => void }
const Ctx = createContext<UiState | null>(null)

export function UiProvider({ children }: { children: React.ReactNode }) {
  const [genieOpen, setGenieOpen] = useState(false)
  const [addressOpen, setAddressOpen] = useState(false)
  const value = useMemo(() => ({ genieOpen, setGenieOpen, addressOpen, setAddressOpen }), [genieOpen, addressOpen])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useUi() {
  const s = useContext(Ctx)
  if (!s) throw new Error("useUi outside UiProvider")
  return s
}

"use client"
/**
 * Toasts on Base UI: announced politely to screen readers, swipe or Escape to dismiss, paused while hovered or
 * focused. Use: const toast = useToast(); toast({ title: "Added to cart", tone: "success" }).
 * Toasts never carry urgency ("only 2 left!"): they confirm what the user just did.
 */
import { Toast } from "@base-ui/react/toast"
import { AlertTriangle, CheckCircle2, Info, X } from "lucide-react"
import { cn } from "@/lib/utils"

type Tone = "success" | "info" | "warning"
const ICON = { success: CheckCircle2, info: Info, warning: AlertTriangle }
const ICON_COLOR = { success: "text-veg", info: "text-ink-2", warning: "text-warning" }

export function ToastProvider({ children }: { children: React.ReactNode }) {
  return (
    <Toast.Provider timeout={4000} limit={3}>
      {children}
      <Toast.Portal>
        <Toast.Viewport className="fixed inset-x-0 bottom-[calc(84px+env(safe-area-inset-bottom))] z-60 mx-auto flex w-[min(420px,calc(100vw-26px))] flex-col gap-2 md:bottom-6">
          <ToastList />
        </Toast.Viewport>
      </Toast.Portal>
    </Toast.Provider>
  )
}

function ToastList() {
  const { toasts } = Toast.useToastManager()
  return toasts.map((t) => {
    const tone = (t.type as Tone) || "info"
    const Icon = ICON[tone] ?? Info
    return (
      <Toast.Root key={t.id} toast={t} className={cn(
        "glass flex items-start gap-3 rounded-card p-[14px] pr-2 shadow-(--shadow-float) select-none",
        "transition-[opacity,transform] duration-(--duration-sheet) ease-(--ease-spring)",
        "data-starting-style:translate-y-4 data-starting-style:opacity-0 data-ending-style:translate-y-2 data-ending-style:opacity-0 data-ending-style:duration-(--duration-fast)",
      )}>
        <Icon aria-hidden className={cn("mt-0.5 size-5 shrink-0", ICON_COLOR[tone])} />
        <div className="min-w-0 flex-1">
          <Toast.Title className="type-headline text-sm" />
          <Toast.Description className="type-caption text-ink-2" />
        </div>
        <Toast.Close aria-label="Dismiss" className="grid size-8 shrink-0 place-items-center rounded-full text-ink-2 hover:bg-black/5 focus-visible:outline-3 focus-visible:outline-accent-600">
          <X className="size-4" aria-hidden />
        </Toast.Close>
      </Toast.Root>
    )
  })
}

export function useToast() {
  const manager = Toast.useToastManager()
  return ({ title, description, tone = "info" }: { title: string; description?: string; tone?: Tone }) =>
    manager.add({ title, description, type: tone })
}

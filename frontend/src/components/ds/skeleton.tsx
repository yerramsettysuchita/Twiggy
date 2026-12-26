/** Shimmer skeletons: a soft light band sweeps across grey shapes (a still grey block with reduced motion). */
import { cn } from "@/lib/utils"

export function Skeleton({ className, ...props }: React.ComponentProps<"div">) {
  return <div aria-hidden data-slot="skeleton" className={cn("skeleton-shimmer rounded-sm", className)} {...props} />
}

export function SkeletonText({ lines = 3, className }: { lines?: number; className?: string }) {
  return (
    <div aria-hidden className={cn("flex flex-col gap-2", className)}>
      {Array.from({ length: lines }, (_, i) => (
        <Skeleton key={i} className={cn("h-3.5", i === lines - 1 ? "w-3/5" : "w-full")} />
      ))}
    </div>
  )
}

/** The loading shape of a restaurant card: photo, name, one meta line, one safety line. */
export function SkeletonCard({ className }: { className?: string }) {
  return (
    <div aria-hidden className={cn("overflow-hidden rounded-card bg-white shadow-(--shadow-card)", className)}>
      <Skeleton className="aspect-[4/3] rounded-none" />
      <div className="flex flex-col gap-2 p-[16px]">
        <Skeleton className="h-4 w-2/3" />
        <Skeleton className="h-3.5 w-5/6" />
        <Skeleton className="h-3.5 w-1/2" />
      </div>
    </div>
  )
}

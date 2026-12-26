/**
 * Card: white, radius 20, layered soft shadow, no border. `interactive` lifts on hover (shadow, never a jump
 * that moves the layout). Media inside a card uses radius 16 when inset, or the card's own top corners when flush.
 */
import { cn } from "@/lib/utils"

type CardProps = React.ComponentProps<"div"> & { interactive?: boolean; inset?: boolean; "data-force"?: "hover" }

export function Card({ className, interactive, inset = false, ...props }: CardProps) {
  return (
    <div data-slot="card" className={cn(cardStyles(interactive), inset && "p-fib3", className)} {...props} />
  )
}

export const cardStyles = (interactive?: boolean) =>
  cn(
    "relative overflow-hidden rounded-card bg-white shadow-(--shadow-card)",
    interactive && [
      "transition-[box-shadow,transform] duration-(--duration-base) ease-(--ease-out-soft)",
      "hover:-translate-y-0.5 hover:shadow-(--shadow-card-hover) data-[force=hover]:-translate-y-0.5 data-[force=hover]:shadow-(--shadow-card-hover)",
      "focus-within:shadow-(--shadow-card-hover)",
    ],
  )

export function CardBody({ className, ...props }: React.ComponentProps<"div">) {
  return <div className={cn("flex flex-col gap-1 p-fib2 md:p-[16px]", className)} {...props} />
}

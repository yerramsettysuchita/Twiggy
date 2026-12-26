import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

/** Join class names; later Tailwind classes win over earlier conflicting ones. */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

/**
 * The page frame: content up to 1280 px wide, with margins that step up the Fibonacci scale (21, 34, 55 px)
 * as the screen grows, so wide screens get breathing room instead of ever-longer rows.
 */
// the v2 page frame (same as the `page` utility): 1280 px max, 21 / 34 / 55 px gutters
export const PAGE = "mx-auto w-full max-w-[1288px] px-[21px] md:px-[34px] xl:px-[24px]"

/** Indian rupees with tabular digits, e.g. 1234 -> "₹1,234". */
/** +919876543210 -> "+91 98765 43210" (the same shape as services/phone_auth.pretty on the server). */
export function prettyPhone(e164: string | null | undefined): string {
  if (!e164 || e164.length !== 13) return e164 ?? ""
  return `${e164.slice(0, 3)} ${e164.slice(3, 8)} ${e164.slice(8)}`
}

/** "+919512345465" -> "+91 95••• ••465": enough to recognise your own number, not enough to copy it. */
export function maskPhone(e164: string | null | undefined): string {
  if (!e164 || e164.length !== 13) return e164 ? "number on file" : ""
  const d = e164.slice(3)
  return `${e164.slice(0, 3)} ${d.slice(0, 2)}••• ••${d.slice(7)}`
}

export function rupees(n: number) {
  return `₹${Math.round(n).toLocaleString("en-IN")}`
}

/**
 * Server text shown to people uses ₹. The API and MCP keep "Rs" in their text (plain ASCII for agents and
 * logs); this rewrites "Rs 1,234" / "Rs. 99" / "INR 99" only where such text is displayed.
 */
export function inr(text: string): string {
  return text.replace(/\b(?:Rs\.?|INR)\s?(?=\d)/g, "₹")
}

/** Why a restaurant cannot take orders, in words for people (the API's reason codes are for agents). */
export function closedReason(reason?: string | null): string {
  if (!reason) return "Closed now"
  if (reason.startsWith("restaurant_closed")) return "Closed now"
  if (reason.startsWith("outside_delivery_area")) return "Does not deliver to your address"
  return inr(reason.replace(/^[a-z_]+:\s*/, ""))
}

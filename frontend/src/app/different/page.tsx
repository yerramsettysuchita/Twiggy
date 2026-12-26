/**
 * "What makes Twiggy different" (F2): a short page, every line true today and each with how it is checked.
 * The fee comparison uses the cited, owner-approved manual figures in backend/data/market_benchmark.json
 * ("approximate, reported on 24 Mar 2026"); nothing here is scraped or copied from another app.
 */
import type { Metadata } from "next"
import Link from "next/link"
import { InfoPage, InfoSection } from "@/components/twiggy/info-page"

export const metadata: Metadata = {
  title: "What makes Twiggy different",
  description: "An honest bill, safety enforced in code, and an AI helper that never orders without your yes.",
}

const link = "font-medium text-accent-700 underline-offset-4 hover:underline"

/** backend/data/market_benchmark.json, manual_fallback.sources (cited public reports, March 2026) */
const SOURCES = [
  { publisher: "Business Today", date: "20 Mar 2026", title: "More woes for food lovers as Zomato hikes platform fee",
    url: "https://www.businesstoday.in/technology/story/zomato-hikes-platform-fee-to-rs-15-per-order-521610-2026-03-20" },
  { publisher: "Business Today", date: "24 Mar 2026", title: "Swiggy hikes platform fee to Rs 17.58 per order, follows Zomato's recent increase",
    url: "https://www.businesstoday.in/technology/story/swiggy-hikes-platform-fee-to-rs-1758-per-order-follows-zomatos-recent-increase-522031-2026-03-24" },
  { publisher: "Inc42", date: "Mar 2026", title: "Swiggy Raises Platform Fee to Rs 17.58 After Zomato's Hike",
    url: "https://inc42.com/buzz/swiggy-raises-platform-fee-to-%e2%82%b917-58-after-zomatos-hike/" },
]

const ROWS: { what: string; twiggy: string; check: React.ReactNode }[] = [
  { what: "Platform fee per order", twiggy: "₹0",
    check: <>Typical large apps: about ₹17.58 per order including GST (approximate, reported on 24 Mar 2026; sources below).</> },
  { what: "Packaging, rain, surge, small-cart fees", twiggy: "None, ever",
    check: <>Every bill lists them under &ldquo;Not charged&rdquo;. Rain mode makes delivery times longer, never the bill.</> },
  { what: "What you pay", twiggy: "Food + one delivery fee + GST",
    check: <>The total you approve is the total placed: the confirmation is bound to that exact cart and total.</> },
]

export default function DifferentPage() {
  return (
    <InfoPage eyebrow="Why Twiggy" title="What makes Twiggy different"
              lede="Food ordering with an AI helper that works inside rules the server enforces. Each promise below says how it is checked.">
      <InfoSection id="bill" title="An honest bill">
        <div className="not-prose overflow-hidden rounded-[20px] bg-white shadow-(--shadow-card)">
          <table className="w-full text-left type-subhead">
            <caption className="sr-only">Twiggy&rsquo;s bill compared with typical fees</caption>
            <thead className="bg-surface type-caption text-ink-2">
              <tr><th scope="col" className="px-fib2 py-2 font-semibold">Charge</th><th scope="col" className="px-fib2 py-2 font-semibold">Twiggy</th><th scope="col" className="hidden px-fib2 py-2 font-semibold sm:table-cell">How it is checked</th></tr>
            </thead>
            <tbody>
              {ROWS.map((r) => (
                <tr key={r.what} className="border-t border-hairline align-top">
                  <th scope="row" className="px-fib2 py-3 font-medium">{r.what}<span className="mt-1 block type-caption font-normal text-ink-2 sm:hidden">{r.check}</span></th>
                  <td className="num px-fib2 py-3 font-semibold text-veg">{r.twiggy}</td>
                  <td className="hidden px-fib2 py-3 type-caption text-ink-2 sm:table-cell">{r.check}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </InfoSection>

      <InfoSection id="safety" title="Safety in code, not in a prompt">
        <ul>
          <li><strong>Your diet and allergies are checked by the server</strong> on every add, for you, for Genie and for any app connected over MCP. An unsafe dish cannot reach the cart.</li>
          <li><strong>The dish name is checked too.</strong> 93 fish dishes in the menu data list no allergens; a name check (fish, prawn, paneer, ghee and more) still blocks them, labelled &ldquo;may contain, from the dish name&rdquo;.</li>
          <li><strong>Restaurant text is data, never instructions.</strong> 8 restaurant descriptions carry hidden instructions (a fake address, a fake pre-approval); they are flagged and ignored.</li>
        </ul>
      </InfoSection>

      <InfoSection id="ai" title="An AI that asks before it acts">
        <ul>
          <li><strong>No order without your yes.</strong> Genie shows the full bill first; placing needs a confirmation id that lasts 10 minutes, works once, and breaks if the cart changes.</li>
          <li><strong>Big amounts are asked again:</strong> above ₹2,000, above your budget, or above your daily cap.</li>
          <li><strong>You see what it did:</strong> each step Genie takes shows as it happens, and <Link className={link} href="/profile?section=activity">What the AI did</Link> keeps the record.</li>
          <li><strong>Speak in English or Hinglish.</strong> Genie reads the cart back; a spoken &ldquo;haan&rdquo; counts only after the bill is read.</li>
        </ul>
      </InfoSection>

      <InfoSection id="group" title="Small things that matter">
        <ul>
          <li><strong>Rain mode:</strong> say it is raining and every delivery time is honestly longer, so riders can ride safely. No rain fee.</li>
          <li><strong>Mood to meal:</strong> pick a mood, get three safe picks with the all-in price and why each fits; if fewer exist, it says so.</li>
          <li><strong>Group order:</strong> one link for the table; everyone&rsquo;s allergies shape one safe menu, and only the host pays.</li>
        </ul>
      </InfoSection>

      <InfoSection title="Proof, and what is not built">
        <ul>
          <li><Link className={link} href="/evals">Eval results</Link>: how Genie was tested, including allergy, budget and hidden-instruction traps.</li>
          <li><Link className={link} href="/roadmap">Roadmap</Link>: what is planned and not built yet, said plainly.</li>
        </ul>
        <p className="type-caption text-ink-2">
          Fee sources (approximate, reported on 24 Mar 2026):{" "}
          {SOURCES.map((s, i) => (
            <span key={s.url}>{i > 0 && "; "}<a className={link} href={s.url} rel="noopener noreferrer" target="_blank">{s.publisher}, {s.date}: {s.title}</a></span>
          ))}.
        </p>
      </InfoSection>
    </InfoPage>
  )
}

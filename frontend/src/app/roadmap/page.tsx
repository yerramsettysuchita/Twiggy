import type { Metadata } from "next"
import { InfoPage, InfoSection } from "@/components/twiggy/info-page"

export const metadata: Metadata = { title: "Roadmap", description: "What is planned for Twiggy and not built yet." }

export default function RoadmapPage() {
  return (
    <InfoPage eyebrow="Roadmap" title="Planned, not built"
              lede="Nothing on this page works yet. It is listed so the app never pretends otherwise.">
      <InfoSection id="partners" title="Partner with us (restaurants)">
        <p>Not open yet. A partner portal is planned where a restaurant keeps its own menu, prices and allergen lists, sees the same honest bill its customers see, and never pays for placement. Today all 120 restaurants come from a fixed dataset.</p>
      </InfoSection>
      <InfoSection id="ondc" title="Live catalogues via ONDC">
        <p>Today every menu comes from one fixed dataset. The plan is to read real restaurants&rsquo; menus through ONDC, the open network for digital commerce, instead of a catalogue we own:</p>
        <ul>
          <li><strong>Search goes out to the network.</strong> Twiggy, as a buyer app, sends one search (&ldquo;biryani near me&rdquo;) through an ONDC gateway, which broadcasts it to every seller app on the network.</li>
          <li><strong>Answers come back as callbacks.</strong> Each seller app replies on its own time with an <code>on_search</code> callback holding its catalogue: dishes, prices and stock. Results fill in as they arrive.</li>
          <li><strong>The price is checked again at checkout.</strong> Before the bill, Twiggy sends <code>select</code> with the exact cart and the seller answers <code>on_select</code> with today&rsquo;s price and whether each item is in stock. The bill you approve is built from that answer, and the same rules as today apply: allergy and diet checks, the honest bill, and nothing ordered without your yes.</li>
        </ul>
      </InfoSection>
      <InfoSection title="Later">
        <ul>
          <li>Charged UPI and card payments (today: pay on delivery, and Razorpay checkout without charging).</li>
          <li>A rider app (today&rsquo;s riders are fictional).</li>
          <li>Kitchen integration, so an order reaches the restaurant&rsquo;s own system.</li>
        </ul>
      </InfoSection>
    </InfoPage>
  )
}

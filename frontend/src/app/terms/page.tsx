import type { Metadata } from "next"
import { InfoPage, InfoSection } from "@/components/twiggy/info-page"

export const metadata: Metadata = { title: "Terms", description: "The plain terms of using Twiggy." }

export default function TermsPage() {
  return (
    <InfoPage eyebrow="Terms" title="Terms of use"
              lede="Plain terms, in the order they matter.">
      <InfoSection title="What Twiggy is today">
        <ul>
          <li>Restaurants, menus, riders and ratings come from a fixed dataset; no kitchen receives your order yet (see the Roadmap).</li>
          <li>Pay on delivery never collects anything, and online payment opens Razorpay&rsquo;s checkout without charging you.</li>
          <li>Order status moves on a schedule computed from when you ordered, so tracking works end to end.</li>
        </ul>
      </InfoSection>
      <InfoSection title="Your account">
        <ul>
          <li>You need an account to use the store. Keep your password to yourself; sign-in attempts are rate limited and repeated failures lock the account for 15 minutes.</li>
          <li>The sample account shown on the login page is shared by everyone who tries it: anything you put in it can be seen by the next person, and it is reset regularly.</li>
          <li>You can delete your saved addresses at any time from your profile.</li>
        </ul>
      </InfoSection>
      <InfoSection title="Allergy and diet information">
        <p>Twiggy blocks dishes that list your allergens or whose names suggest them, and keeps to your diet. Allergen lists come from the restaurants&rsquo; data and nutrition figures are estimates: for a severe allergy, always confirm with the kitchen.</p>
      </InfoSection>
    </InfoPage>
  )
}

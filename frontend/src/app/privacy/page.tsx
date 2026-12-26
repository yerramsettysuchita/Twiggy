import type { Metadata } from "next"
import { InfoPage, InfoSection } from "@/components/twiggy/info-page"

export const metadata: Metadata = { title: "Privacy", description: "What Twiggy stores, why, and what it never stores." }

export default function PrivacyPage() {
  return (
    <InfoPage eyebrow="Privacy" title="What Twiggy keeps, and why"
              lede="Only what ordering needs, and nothing sold or shared.">
      <InfoSection title="What is stored">
        <ul>
          <li>Your account and profile: email, name, diet, allergies, spice tolerance, city, budget and daily spending cap.</li>
          <li>Your saved delivery addresses: the lines you typed and the point you placed on the map, so the rider finds you.</li>
          <li>Your carts, orders and any issue you report, plus a log of the actions Genie took for you.</li>
          <li>Your Genie conversations, so a chat can continue.</li>
          <li>Notifications and your notification settings; a browser push address if you allow push.</li>
        </ul>
      </InfoSection>
      <InfoSection title="What is never stored in readable form">
        <ul>
          <li>Passwords, sign-in tokens and email codes: only hashes.</li>
          <li>Your IP address for Genie&rsquo;s rate limits: only a salted hash. Sign-in rate limits keep the IP for lockouts and a hash of the email.</li>
          <li>Card or UPI details: they are entered on Razorpay&rsquo;s checkout and never reach Twiggy.</li>
        </ul>
      </InfoSection>
      <InfoSection title="Your location">
        <ul>
          <li>Asked only when you tap &ldquo;Use my current location&rdquo;, and used once to place the pin. Twiggy never tracks you in the background.</li>
          <li>To fill in the street and pincode, our server sends the pin&rsquo;s point (never your name or email) to OpenStreetMap&rsquo;s Nominatim service, at most once a second, and keeps the answer in a short cache.</li>
          <li>You can say no: search for your address or pick it on the map instead.</li>
        </ul>
      </InfoSection>
      <InfoSection title="What is never done">
        <ul>
          <li>No advertising trackers, no selling or sharing of your data.</li>
          <li>Promotional notifications respect quiet hours and a daily cap, and every notification records why it was sent.</li>
        </ul>
      </InfoSection>
    </InfoPage>
  )
}

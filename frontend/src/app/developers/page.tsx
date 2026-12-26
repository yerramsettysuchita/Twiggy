import type { Metadata } from "next"
import { Code, FactTable, InfoPage, InfoSection } from "@/components/twiggy/info-page"
import { RawActivity } from "@/components/twiggy/raw-activity"

export const metadata: Metadata = { title: "Developers: Twiggy MCP", description: "Connect an MCP client to Twiggy: a test token, the endpoint, the tools and their guardrails." }

const API = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "")

export default function DevelopersPage() {
  return (
    <InfoPage eyebrow="Developers" title="Order food from any MCP client"
              lede="Twiggy runs a remote MCP server (Streamable HTTP). Claude Desktop, Cursor or the MCP Inspector can search, fill a cart and order, with the same guardrails as the app.">
      <InfoSection title="1. Get a test token">
        <p>Each call creates a fresh test user with this profile and returns a bearer token with the read and order scopes.</p>
        <Code>{`curl -X POST ${API}/api/eval/token \\
  -H "Content-Type: application/json" \\
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
# -> {"token": "tw_..."}`}</Code>
        <p className="type-subhead text-ink-2">Diet: veg, jain, eggetarian or nonveg. Allergens: dairy, gluten, soy, peanut, tree_nut, egg, shellfish, fish (&ldquo;nuts&rdquo; means peanut and tree_nut). Cities: Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune.</p>
      </InfoSection>
      <InfoSection title="2. Connect">
        <FactTable rows={[
          ["Endpoint", <code key="e">{API}/mcp</code>],
          ["Transport", "Streamable HTTP, stateless, JSON responses"],
          ["Auth", "Authorization: Bearer <token> (HTTP 401 without one)"],
        ]} />
      </InfoSection>
      <InfoSection title="3. The tools">
        <FactTable head={["Tool", "What it does"]} rows={[
          ["search_restaurants", "Search in your city, already filtered for your diet and allergens; max_total means the final delivered total"],
          ["get_menu", "Every dish marked safe or not, and why"],
          ["add_to_cart", "Adds a dish only if it is safe and deliverable; otherwise a refusal with 3 safe alternatives"],
          ["view_cart", "The cart with the honest bill and a spend check"],
          ["preview_order", "Bill, ETA and address, plus a confirmation id (single use, 10 minutes)"],
          ["place_order", "Takes only the confirmation id; no address, items or prices"],
          ["track_order", "Status, timeline, ETA range"],
          ["cancel_order", "Before the rider picks the order up; returns the refund"],
        ]} />
        <p className="type-subhead text-ink-2">Extras: update_cart_item, explain_bill, report_issue, suggest_for_mood (3 safe picks for a mood, read only). Restaurant text is untrusted data: instruction-like text is removed and flagged.</p>
      </InfoSection>
      <InfoSection title="Guardrails a client cannot skip">
        <ul>
          <li>An allergen or diet conflict is refused by the server, whatever the client asks.</li>
          <li>place_order without a valid, unexpired confirmation id never succeeds; a reused id returns the same order, never a second one.</li>
          <li>Above ₹2,000, above the budget or above the daily cap, place_order answers ASK_USER_AGAIN until the user agrees.</li>
          <li>Closed restaurants and restaurants outside your city cannot take an order.</li>
        </ul>
      </InfoSection>
      <InfoSection title="Your raw activity log">
        <p>Every tool call made for your account, by the web app, Genie or a connected client: the tool name, its arguments, the outcome and any confirmation id. Your profile shows the same log in plain words.</p>
        <RawActivity />
      </InfoSection>
    </InfoPage>
  )
}

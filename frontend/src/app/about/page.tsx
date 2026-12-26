/**
 * About Twiggy, and "Get the Twiggy app": the QR code is drawn here on the server at build time, as an inline SVG of
 * the live site's address (no image request, no QR script in the browser), plus the APK link once it exists.
 */
import type { Metadata } from "next"
import Link from "next/link"
import QRCode from "qrcode"
import { EatingScene } from "@/components/brand/eating-scene"
import { InfoPage, InfoSection } from "@/components/twiggy/info-page"
import { InstallHint } from "@/components/twiggy/pwa"

export const metadata: Metadata = { title: "About Twiggy", description: "Honest food ordering for the AI era, built for India AI Open Round 2." }

const SITE = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000"
/** Set once the Android build exists (the PWABuilder APK build); until then the banner offers the PWA install only. */
const APK = process.env.NEXT_PUBLIC_APK_URL || undefined
const link = "font-medium text-accent-700 underline-offset-4 hover:underline"

export default async function AboutPage() {
  const qr = await QRCode.toString(SITE, { type: "svg", margin: 0, errorCorrectionLevel: "M", color: { dark: "#2B2118", light: "#FFFFFF" } })
  return (
    <InfoPage eyebrow="About" title="Honest food ordering for the AI era"
              lede="Twiggy is food ordering with an AI helper, Genie, that can search, fill a cart and order, but only inside rules the server enforces.">
      <InfoSection title="Four promises, kept in code">
        <ul>
          <li><strong>The bill you approve is the bill you pay:</strong> food, one delivery fee and GST. No platform, packaging, rain, surge or small-cart fees.</li>
          <li><strong>Your diet and allergies are enforced by the server,</strong> not by a prompt. An unsafe dish cannot be added to the cart, by you, by Genie or by any app that connects to Twiggy.</li>
          <li><strong>The AI never orders without your yes.</strong> Every order needs a preview first; an order above ₹2,000 or above your budget asks you again.</li>
          <li><strong>You can see everything the AI did:</strong> each tool call Genie makes is shown as it happens.</li>
        </ul>
      </InfoSection>
      {/* comic identity: the meal scene (owner-generated art, an original drawing until it exists) */}
      <EatingScene className="h-auto w-full rounded-[20px]" />
      <InfoSection title="Where it comes from">
        <p>A solo build for the India AI Open Round 2 (AccioJob). The 120 restaurants and 3,000 dishes come from the contest dataset; their names, prices and ratings are kept exactly as given. Riders are fictional.</p>
      </InfoSection>
      <InfoSection id="get-app" title="Get the Twiggy app">
        <div className="not-prose grid items-center gap-fib3 sm:grid-cols-[1fr_auto]">
          <div className="space-y-fib2">
            <p>Scan the code with your phone to open Twiggy, then add it to your home screen. It installs as an app from the browser: full screen, with order updates as notifications.</p>
            <div className="space-y-2"><InstallHint /></div>
            {APK && <p><a href={APK} className={link}>Download the Android app (APK)</a></p>}
          </div>
          <div className="w-fit rounded-[16px] bg-white p-fib2 shadow-card">
            <div role="img" aria-label={`QR code that opens ${SITE}`} className="size-36 [&_svg]:h-full [&_svg]:w-full"
                 dangerouslySetInnerHTML={{ __html: qr }} />
          </div>
        </div>
      </InfoSection>
      <InfoSection title="More">
        <ul>
          <li><Link className={link} href="/different">What makes Twiggy different, and how each promise is checked</Link></li>
          <li><Link className={link} href="/developers">Developers: connect to the Twiggy MCP server</Link></li>
          <li><Link className={link} href="/evals">Eval results: how Genie was tested</Link></li>
          <li><Link className={link} href="/roadmap">Roadmap: what is planned and not built</Link></li>
        </ul>
      </InfoSection>
    </InfoPage>
  )
}

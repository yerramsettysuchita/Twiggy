/**
 * Digital Asset Links for the Android app (a Trusted Web Activity built with PWABuilder).
 * Android opens the site full screen, without a browser bar, only if this file names the app's package and
 * the SHA-256 fingerprint of its signing key. Both come from env, so a new APK needs no code change:
 *   ANDROID_PACKAGE_NAME=app.twiggy.genie
 *   ANDROID_SHA256_FINGERPRINTS=AB:CD:...  (comma separated; the PWABuilder key and the Play signing key)
 * Without them the file is an empty list: valid, and the app still works, with a browser bar.
 */
import { connection } from "next/server"

export async function GET() {
  await connection() // read the env at request time, not at build time
  const pkg = (process.env.ANDROID_PACKAGE_NAME || "").trim()
  const prints = (process.env.ANDROID_SHA256_FINGERPRINTS || "").split(",").map((s) => s.trim()).filter(Boolean)
  const body = pkg && prints.length
    ? [{ relation: ["delegate_permission/common.handle_all_urls"],
         target: { namespace: "android_app", package_name: pkg, sha256_cert_fingerprints: prints } }]
    : []
  return Response.json(body, { headers: { "Cache-Control": "public, max-age=3600" } })
}

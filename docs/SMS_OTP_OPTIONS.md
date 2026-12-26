# Sending login OTPs by SMS to Indian numbers: options

Written 25 Dec 2026 for round 2, Batch E (phone number becomes mandatory). Research only: no account has been
created and no key added. Prices below come from public pages found on 25 Dec 2026. Many are vendor blogs that
disagree with each other, so every figure is marked "to confirm" until it is read on the provider's own pricing page
at sign-up.

## What we need

- An OTP SMS to a +91 mobile number for sign-up and log-in. Email becomes optional (receipts only).
- It must work by 27 Dec 2026 and keep working without the owner until 31 Jan 2027.
- It must cost close to nothing at demo volume (tens to a few hundred OTPs).
- Judges need a sample account that never sends a real SMS: a fixed test number and a fixed code.
- It must fit the existing design: the backend creates the code, stores only its hash (as `email_codes` does now),
  rate-limits per number and per IP, locks out after 5 failures, and sends through a pluggable provider. With no key
  set, a dev outbox is used instead (like `dev_mailbox`), so tests never call a real or paid API.

## The constraint that decides it: DLT

Indian telecom rules (TRAI) require every business SMS to go out under a DLT-registered entity, sender ID (header) and
message template. Unregistered messages are blocked by the operators. Registering our own entity typically takes
several days to weeks, needs business documents, and costs about ₹5,900 including GST (one source, to confirm).
**That cannot be done before the 27 Dec deadline.** So the realistic choices are providers that send through their
own registered route and template:

| | Firebase Phone Auth (Google) | Message Central VerifyNow | MSG91 OTP | Twilio Verify |
|---|---|---|---|---|
| Our own DLT registration | Not needed: Google's own route (sources disagree on the details) | Not needed, per the provider ("No DLT registration needed for OTP") | **Needed** (entity, header, template) | **Needed** for a local sender; an international route skips it but shows a numeric sender |
| Price per OTP to India | About $0.07 (≈ ₹6) per SMS; first 10 SMS a day not billed | About ₹0.30 (blogs quote ₹0.12–0.20) | About ₹0.18–0.25 + 18 % GST | $0.05 per verification + SMS fee (≈ ₹0.45+ in total) |
| Free tier | 10 SMS a day free, but only on the Blaze (pay-as-you-go) plan with a billing account and card | Free credits on sign-up, per the provider (amount to confirm) | Small trial credit, to confirm | Trial credit; trial accounts can text only verified numbers |
| Setup time | About 1 hour (console, enable Phone, add billing, authorise domain) | About 1 hour if no KYC is needed (to confirm) | Days to weeks (DLT approval) | Days (DLT) |
| Test numbers without SMS | **Yes, built in**: up to 10 fictional numbers with fixed codes, no SMS sent, no quota used | Not documented; we would do it in our own code | Not built in; our own code | Not built in; our own code |
| How it fits our backend | Different trust model: the browser runs Firebase's SDK and reCAPTCHA, then our backend verifies a Firebase ID token (service account). Adds about 100 KB+ of JS and a third-party captcha to the login page, which may cost Lighthouse points | Server to server: our backend creates and checks the code (or asks the API to), same shape as our email OTP | Server to server | Server to server |
| Sender shown to the user | Google's sender | The provider's shared sender | Our own header after DLT | Our header after DLT, or a number |

Sources: [logto](https://blog.logto.io/firebase-authentication-pricing), [supertokens](https://supertokens.com/blog/firebase-pricing),
[startmessaging: Firebase in India](https://startmessaging.com/blog/firebase-phone-auth-cost-india-vs-otp-api),
[Google: test phone numbers](https://cloud.google.com/identity-platform/docs/test-phone-numbers),
[Firebase phone auth docs](https://firebase.google.com/docs/auth/flutter/phone-auth),
[messagecentral.com](https://www.messagecentral.com/en-in), [messagecentral: OTP pricing in India](https://www.messagecentral.com/en-in/blog/sms-otp-pricing-india),
[signops: OTP cost and DLT](https://signops.dev/blog/sms-otp-cost-india/), [richautomate: MSG91 pricing](https://richautomate.in/blog/msg91-pricing-india-2026),
[authgear: OTP providers compared](https://www.authgear.com/post/best-otp-service-providers/),
[messagecentral: Twilio alternatives](https://www.messagecentral.com/blog/twilio-verify-alternative-india),
[onlinesmsservice vs Twilio](https://onlinesmsservice.com/vs-twilio),
[startmessaging: OTP without DLT](https://startmessaging.com/blog/otp-providers-without-dlt-india).

MSG91 and Twilio are ruled out for this deadline by DLT alone.

## Recommendation: Message Central VerifyNow behind our own pluggable sender, Firebase as the fallback

1. **Message Central VerifyNow.** It needs no DLT on our side, has a free sign-up credit and costs about ₹0.30 an OTP
   (₹30 for 100 logins). It fits the code we already have: server to server, codes hashed, our own rate limits and
   lockout, and no extra JavaScript or captcha on the login page, so Lighthouse stays at 95+. On sign-up, three
   things must be confirmed before we rely on it:
   - (a) it needs no KYC documents we cannot give in a day;
   - (b) the size of the free credit;
   - (c) the price on its own pricing page.
2. **Fallback: Firebase Phone Auth.** Use it if any of those fail. Google runs the route, so we need no DLT, and the
   first 10 SMS a day are free. But it needs a billing card on the Blaze plan, puts reCAPTCHA and the Firebase SDK on
   the login page, and costs about ₹6 an SMS after the free 10.
3. **Either way, the judges' account and the tests never touch the provider.** The fixed test number is handled in
   our own code before any provider is called (below), and with no key set every code goes to a dev SMS outbox
   (disabled in production), exactly as email does today.

## The plan that does not depend on the provider

- **Phone on the account.** A required `phone` field (E.164, +91 and 10 digits starting 6–9), stored once per account.
  It is validated in the service layer, so REST, MCP and Genie share one rule. Email becomes optional.
- **Phone OTP flows.** Sign-up and log-in send a 6-digit code to the phone. The code lasts 10 minutes and only its hash
  is stored (the existing `email_codes` pattern, with the channel added). Limits: per number and per IP, and a
  15-minute lockout after 5 failures. Error messages stay generic, so they never reveal whether a number has an
  account.
- **Sample account for judges, shown on the login page.** A fixed test number (for example `+91 90000 00001`) with a
  fixed code (for example `246810`). Both come from environment variables (`DEMO_PHONE`, `DEMO_PHONE_CODE`), so
  production can change them. Requests for that number never reach the SMS provider. The account cannot change its
  phone number, and it keeps the normal rate limits.
  - Caveat: any +91 number starting 6–9 could belong to a real person, who then could not sign up with it. We pick
    one from a block unlikely to be allocated and document it.
- **Phone on the order and on the delivery partner card.** The order stores the phone at checkout, taken only from the
  profile, like the address. The fictional rider card shows "Rider will call +91 •••••• 0001" (masked), and the
  order page shows the full number to its owner.
- **Existing email accounts.** On the next login they see one step, "Add your mobile number", with an OTP to the
  phone, before they can order. Browsing stays open; ordering waits for a verified phone.
- **Eval token.** `POST /api/eval/token` keeps its exact contract and gets a placeholder verified phone, so the hidden
  tests are unaffected.

## What you (the owner) would add to `.env` yourself

I never write to `.env`. For the recommended option, after you create the Message Central account:

| Key | What it is | Secret? |
|---|---|---|
| `SMS_PROVIDER` | `messagecentral` (or `firebase`, or empty for the dev outbox) | no |
| `MESSAGECENTRAL_CUSTOMER_ID` | the customer id shown on the Message Central dashboard | yes |
| `MESSAGECENTRAL_AUTH_KEY` | the API key / password from the dashboard, used to get a short-lived auth token | yes |
| `SMS_REAL_ALLOWLIST` | while testing: only these numbers get a real SMS (like `EMAIL_REAL_ALLOWLIST`) | no |
| `DEMO_PHONE`, `DEMO_PHONE_CODE` | the judges' sample number and fixed code (defaults are in the code) | no |

For the Firebase fallback instead:

| Key | What it is | Secret? |
|---|---|---|
| `SMS_PROVIDER` | `firebase` | no |
| `NEXT_PUBLIC_FIREBASE_API_KEY`, `NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN`, `NEXT_PUBLIC_FIREBASE_PROJECT_ID` | the web app config from the Firebase console (public by design) | no |
| `FIREBASE_SERVICE_ACCOUNT_JSON` | the service account key for verifying ID tokens on the server | yes |

The exact credential names are confirmed against the provider's dashboard and API docs at sign-up, before any
integration code is written. The names above are the ones our code would read.

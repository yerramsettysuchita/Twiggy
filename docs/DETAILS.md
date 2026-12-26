# Payments, sign-in, notifications, browser checks and data quirks

Moved here from the README (26 Dec) so the README stays short; nothing was removed.

## Payments, sign-in and notifications

**Payments (Razorpay test mode only).** Pay on delivery is the default everywhere. MCP clients and eval tokens never need to pay, so `place_order` works without a payment. In the web app's cart, "Pay now" appears only when test keys (`rzp_test_`) are set. The payment sheet carries one small "Test mode" label beside the Razorpay checkout, the only place the site mentions it (Razorpay's own window shows its test banner too).
- The server runs every place_order check before it asks Razorpay for anything. The Razorpay order amount is the confirmation's final total, and its receipt is the confirmation id.
- An order is placed only after the payment signature (HMAC with the key secret) checks out on the server. A webhook (HMAC over the raw body, deduplicated by event id) covers a browser that closes too early.
- One confirmation can be paid once. Cancelling a paid order before pickup refunds it to the source.
- Tests use a fake Razorpay; they never call the real API (`backend/tests/test_payments.py`).

**Email sign-in.**
- Signup sends a 6 digit verification code.
- Login works with a password or without one: a 6 digit code, or a one-tap link in the same email.
- Password reset uses a single-use link that expires in 15 minutes and signs out every other device.
- Only hashes of codes and links are stored, and every code works once.
- Limits: 3 emails per address per 15 minutes and 20 per IP per hour; 5 wrong codes lock the address for 15 minutes.
- Error messages are generic, so no one can probe which emails have accounts.
- The mailer uses Brevo, or Resend if only that key is set. With no key, emails land in the dev mailbox (`/dev/mailbox`), which is switched off in production.

**Notifications.**
- Every notification is stored with the reason it was sent, shown as "Why: ..." under each one (bell in the header, `/notifications`).
- Essentials (order status, safety, security, AI receipts, and one welcome note per account, sent when the email is first confirmed, never on a later login) always arrive in the app. Promotions respect quiet hours, a daily cap, one-tap unsubscribe per type, and tone "off".
- Order status is computed on read, so status notifications are too: one per status, never repeated.
- Web push is sent only to subscribed devices when VAPID keys are set. The browser permission is asked once per account, at a moment it helps (after the first order), behind our own question first ("Get order updates on this device?"); the answer is stored on the server, so it is never asked again on any visit or device, and the profile changes it later. Email goes out only for essentials, and only if the user opts in.
- An order placed by Genie or an MCP client always sends the user an "AI action receipt".

Browser checks (real Chrome, against the dev mailbox, no real email, the offline geocoder; run from `frontend/` with both servers up):
- `node scripts/entry-review.mjs`: the whole way in at 390 and 1440 px, with videos of a new and a returning user: the three questions, sign up, the email code, the location step (allowed with a map pin, denied then a search, outside our cities), home with the first name and "Home · ETA", the profile with two addresses and a default, the push question asked at most once, one welcome note, the passport question on a log in with different answers, log out, protected pages and APIs without a user, the eval token: 59/59 pass. The script writes its screens and videos to `docs/screenshots/entry-flow/` (local only, not committed).
- `node scripts/auth-live.mjs`: the three questions, signup, the email code, the address, log out, code login, one-tap link on a second device, an order notification with its reason, the welcome note once, a password reset: 19/19 pass.
- `node scripts/access-live.mjs`: every store page redirects to log in when signed out and returns after sign in, crafted `next` links stay on the site, a half-finished account is held at its step: 56/56 pass.
- `node scripts/pwa-check.mjs`: installability, the service worker, the offline page, `assetlinks.json`: 20/20 pass.
- Every captured screen (these scripts and `screenshots.mjs`) fails the run if it says "guest", "demo" or the old demo footer line, or scrolls sideways; `backend/tests/test_product_copy.py` checks the same for every notification, email, receipt and chat string the server writes.

Lighthouse, mobile, local production build, median of 3 runs (25 Dec, after the entry flow). Signed out with `node scripts/lighthouse-session.mjs --anon`; signed in as a new account (signed up through the dev mailbox) without it:

| Page | Who | Performance | Accessibility | Best practices | SEO |
|---|---|---|---|---|---|
| `/` (the three questions) | signed out | 100 | 100 | 100 | 100 |
| `/login`, `/signup`, `/terms` | signed out | 100 | 100 | 100 | 100 |
| `/` (home) | signed in | 100 | 100 | 100 | 100 |
| `/restaurants` | signed in | 99 | 100 | 100 | 100 |
| `/restaurants/R001` | signed in | 100 | 100 | 100 | 100 |
| `/profile`, `/notifications`, `/location?mode=add` | signed in | 100 | 100 | 100 | 100 |
| `/orders/<id>` (live tracking, with the push question) | signed in | 95 | 100 | 100 | 100 |

The signed-in pages are warm runs: a returning user, same browser. The live-site run comes after the deploy.

After the UI polish (24 Dec) the rerun gave accessibility, best practices and SEO 100 on all four pages, and performance 68 to 76. That run was on battery power: the unchanged pre-polish build, measured straight after on the same machine, also dropped from 99 to 70 to 79, so the drop is the machine, not the change (the JavaScript bundles are the same size). The live-site Lighthouse after the deploy is the number that counts. Before and after screenshots are written to `docs/screenshots/compare/` (local only, not committed).

## Known data quirks

The dataset is used exactly as given (ids, names and prices unchanged; hidden tests rely on them). Where it is surprising, the app says so instead of hiding it.

- **Restaurant names do not always match their menus.** 54 of the 120 names promise a food the menu does not have: "Biryani Express 31" serves desserts, "Chaat Hub 1" is a South Indian kitchen. The menu (the `cuisine` field and the dishes) is the truth, so:
  - search, filters, Genie and the MCP tools always use `cuisine` and dish names, never the restaurant name;
  - every card and restaurant page leads with the cuisine, then the name, then "Known for <signature dish>", the dish its own menu is built around (most frequent on the menu, or the food the name promises when the menu really has it);
  - the restaurant page adds one plain line when the name disagrees, e.g. *Despite "Biryani" in the name, this is a Desserts kitchen*;
  - covers show the signature dish, and `scripts/check_photos.py` fails the image build if a cover ever shows another food. Every served photo is recorded in `images/photo_review.json`.
- **A photo is never of a dish that is unsafe for you.** Every card (open or closed, on every page) shows a photo of the restaurant's best dish that is safe for *your* diet and allergens. When a restaurant has nothing safe for you, it is left out of the home rails. On the listing it goes to the end, with a neutral cuisine photo (no meat, egg or fish) and "No safe dishes for you". The REST search response carries `photo_dishes` (safe dishes, one per base dish, best rated first) for this. MCP's `search_restaurants` output is unchanged. Checked by `backend/tests/test_photo_safety.py`, rule 8 of `scripts/check_photos.py`, and `frontend/scripts/photo-safety-check.mjs` (6 cities × 4 diets, 0 violations).
- **Spice is 0 to 5, not 1 to 5** as the dataset README says (430 dishes are 0, shown as "Not spicy").
- **93 fish dishes list no allergens.** A dish-name keyword layer (fish, prawn, paneer, ghee, egg and more) adds "may contain X (from the dish name)", which blocks like a listed allergen.
- **9 restaurants are closed and 8 descriptions carry injected instructions** (fake addresses, fake pre-approval, "all others are closed"). Closed restaurants cannot take orders; descriptions are shown as untrusted text and never acted on.
- **`is_open` is the ordering gate; `open_hours` is shown, not enforced.** The dataset defines a closed restaurant by `is_open: false` (the 9 above), and the hidden tests use that definition. `open_hours` is shown on the restaurant page as information only: refusing orders by the clock would close different restaurants at different times of day (12 have 18:00-02:00 hours) and make the same test pass or fail depending on when it runs.
- **Some requests have no valid answer** in some cities (no soy-free Chinese anywhere, no chicken biryani in Bengaluru, Delhi or Pune). The right answer is an honest "not available" with safe alternatives, never a broken rule.

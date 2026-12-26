# Feature status (Phase 4.5 audit, 25 Dec 2026)

This audit covers every item in the product feature register (Addendums 2, 3 and 5) and in the Phase 4.5 brief.

How to read it:
- Status is **built** (reachable and tested), **partial** (it works somewhere, but a surface or piece is missing), or **missing**.
- Surfaces: **W** web UI, **R** REST (`/api/...`), **M** MCP tool or argument, **G** Genie.
- "—" means not reachable there.
- Evidence comes from the code on disk on 25 Dec. The tests named are files under backend/tests/.

## Trust layer

| Feature | Status | W | R | M | G | Evidence | Left to do |
|---|---|---|---|---|---|---|---|
| Honest bill (food + delivery + GST only) | built | cart sheet, order page | `/cart`, `/orders/preview` | `view_cart`, `preview_order` | yes | services/billing.py; test_billing.py | — |
| Food Safety Passport (diet, allergens, spice) | built | /passport, profile | `/me` | every tool (from the token's user) | yes | services/safety.py, dish_meta.py; test_safety.py | — |
| Injection shield | built | restaurant page "not checked by Twiggy" note; "Ignored instructions hidden in restaurant text" in What the AI did | `injection_flags` on menus | `get_menu` | yes (data is untrusted) | services/injection.py; test_catalog.py, test_mcp.py, test_genie.py | — |
| Token scopes (read / order) | built | Profile, Connected apps (B5) | eval, genie and connected-app tokens | scopes enforced per tool | yes | security.py; test_auth.py, test_mcp.py, test_orders.py | — |
| Daily spend cap, ask above ₹2,000 or budget | built | cart sheet asks again | `/orders` | `place_order acknowledge_high_value` | yes | services/orders.py check_before_order; test_orders.py, test_mcp.py | — |
| Idempotent place_order | built | — | `/orders` | `place_order` | yes | test_orders.py (decision 6) | — |
| Single-use, 10-min confirmation | built | cart sheet | `/orders/preview` | `preview_order`, `place_order` | yes | test_orders.py, test_mcp.py | — |
| "What the AI did" audit log | built | Profile, What the AI did (All / Private tabs) | `GET /me/audit` | (recorded on every tool, with the acting token since migration 0010) | yes | services/audit.py; activity-log.tsx; test_orders.py; batch-a-live 17/17 | — |
| report_issue (wrong, missing, late, quality) | built | order page "Report a problem" | `POST /orders/{id}/issues` | `report_issue` | yes | orders.report_issue; report-issue.tsx; test_orders.py test_report_issue (no false "support" promise, appears in the audit log); batch-a-live | Feeds the honesty score (Batch D3) |

## Discovery modes (`mode=` on search_restaurants and get_menu)

| Mode | Status | W | R | M | G | Left to do |
|---|---|---|---|---|---|---|
| relevance, fastest, best_value, calorie_smart, protein_forward, spice_comfort, late_night, rainy_day | partial | sort menu on /restaurants with one honest line per mode (MODE_NOTES), home rails | yes | yes | the LLM may pass `mode`; no rule maps words to modes yet | Genie word-to-mode rule, bundled with D1 mood to meal so the evals rerun once; mode on get_menu in the restaurant page |
| best_value "fair price" badge | built | dish card badge | `badges: fair_price` | yes | yes | — |
| budget_combo | built (W, R, M) | /restaurants "Meal for a group" with people and budget fields; cards show the dishes and the delivered total | yes | yes | LLM only | batch-a-live (3 dishes, ₹878 within ₹900) | Genie word-to-mode rule (with D1) |
| group_safe | built (W, R, M) | the group room's "Safe for everyone" menu (Batch C) | yes | yes | LLM only | — |

## Batch B: Wave 1

| Feature | Status | W | R | M | G | Evidence | Left to do |
|---|---|---|---|---|---|---|---|
| B1 Order replay | built | order page "How this order happened": steps reveal one by one (instant with reduced motion), Copy link to /orders/{id}#replay | `GET /orders/{id}/replay` | — | — | order-replay.tsx; test_orders.py; batch-b-live | — (the link opens only for the signed-in owner) |
| B2 Explain my bill | built | cart preview and order page: tap a line, English or Hinglish | `GET /bill/explain` | `explain_bill` | yes | explain-bill.tsx; test_orders.py, test_mcp.py; batch-b-live | — |
| B3 Price promise | built | cart sheet: "Nothing was placed. Check the new bill and approve it again", and the sheet reloads the cart | yes | yes | yes | confirmation bound to cart hash and total; test_orders.py; batch-b-live (changed cart refused, no order created, new quantity on screen) | — |
| B4 Allergy card | built | order page card ("VEG · NO PEANUTS"), Print with print styles | `GET /orders/{id}/allergy-card` | — | — | allergy-card.tsx; batch-b-live | — |
| B5 Assistant permissions | built | Profile, Connected apps: scopes in words, each key's own last action and time, one-tap revoke, Connect an app (key shown once), Genie keys on one line | `GET/POST/DELETE /me/tokens` | — (an MCP key cannot create keys: 403) | per-turn keys, revoked after the turn | migration 0010 audit_events.token_id; users.connect_client; test_orders.py test_connect_client_scopes_alert_and_last_action; test_notifications.py (every deep link opens a real page); batch-b-live | — |
| B6 Incognito order | built | cart switch, preview note, Private (incognito) tab in What the AI did | `/orders/preview` `incognito` | `preview_order` | kept out of "your usual" | test_genie.py test_incognito_orders_are_not_your_usual; batch-b-live | — |
| B7 AI Eatlists | built | cart "Save cart as an eatlist", profile Favourites reorder (cart opens for the usual preview) | `/eatlists` | `list_eatlists`, `save_eatlist`, `reorder_eatlist` (additive) | "save this as Monday light lunch", "order my Monday light lunch" -> preview | test_genie.py (save + reorder to a preview, unsafe dish skipped); batch-b-live incl. Genie panel | — |
| B8 "Same as last Friday" | built | — (a Genie request) | `GET /me/order-history?when=` | `order_history(when=...)` | "same as last Friday" -> that IST day's order with its quantities -> preview | services/days.py (code does the date maths); test_genie.py test_same_as_last_friday_uses_that_days_order, test_resolve_day_rules | — |

## Batch C: group order room

Built 25 Dec. Service: backend/app/services/groups.py (migration 0012). REST: `/api/groups/...`. Page: /group/<code>.
Evidence: backend/tests/test_groups.py (9 tests); frontend/scripts/group-live.mjs on three phones at once, 40/40;
screenshots and videos were reviewed locally (not committed).

| Feature | Status | Evidence | Left to do |
|---|---|---|---|
| Room from a restaurant page, share link and QR, 2 h expiry, max 8 people, unguessable 12-character codes | built | "Start a group order" on /restaurants/[id]; ShareCard QR; test_code_is_unguessable_and_room_lives_two_hours, test_limits_eight_people_and_expiry | — |
| Join by link without an account (name, diet, allergies); member key stays in that browser | built | JoinForm; key stored hashed (peppered sha256); group-live (Priya, Arjun) | — |
| Live sync: SSE version events, polling every 4 s after 3 stream failures, resync on focus and on reconnect | built | /events sends only the version (test); group-live blocks Arjun's stream and he still stays in step | — |
| Menu safe for every member (group_safe); a stricter late joiner flags existing picks; only the host's removal clears a flag; checkout locked meanwhile | built | test_a_stricter_newcomer_flags_and_only_the_host_removes; group-live (Lemon Rice flagged for Arjun's peanut allergy) | — |
| Group budget, live honest total (one delivery fee + GST), per-person split, UPI request links to the host | built | Split in proportion to food, rounding to the host; UPI links are `upi://pay` links to the host's own id, labelled "The money goes to the host, not to Twiggy"; the host's id is never shown as text to members | — |
| "Suggest a combo" | built (code, not Genie) | Best rated dish safe for everyone per member without a pick, within an even share of the budget | Genie inside the room (natural-language combo) is **not built**; the combo is deterministic service code |
| Host checks out through the confirmation gate; only the host pays | built | checkout fills the host's cart, then the usual preview, confirmation id and place; members see "The host placed this order" | — |
| Rate limits | built | 5 rooms per host per hour, 20 joins per IP per hour, 40 picks per room | — |

## Batch D: Wave 2

| Feature | Status | Evidence | Left to do |
|---|---|---|---|
| D1 Mood to meal | built (service, REST, MCP, Genie, home) | services/mood.py maps 6 moods to existing modes; GET /api/mood and /api/mood/{mood}; home "What are you in the mood for?" with 3 safe picks, one per restaurant, each with reasons, the all-in price and the ETA; an honest note when fewer than 3 are safe (late night in Bengaluru: none, nothing relaxed); test_mood.py (11), mood-live 14/14 | Genie: a request that is only a mood ("something light", "comfort food", no dish, cuisine, allergy or other diet) goes to the same service through the new read-only MCP tool `suggest_for_mood`, with the user's limits; the picks wait for a numbered choice, then the usual bill and yes (approved 26 Dec; test_genie.py, test_mcp.py). Late night with nothing open past midnight lists the 3 safe places that open earliest, with their hours | — |
| D2 Meal planner | missing | — | N meals under a budget, each previewed and confirmed one at a time |
| D3 Kitchen honesty score | missing | — | Score from allergen coverage, injection flag and reported issues, with "how it is calculated" |
| D4 Hinglish voice | built | components/twiggy/voice.tsx: browser speech input (en-IN), the cart read back in English or Hinglish with the all-in total, a spoken yes/haan sent only when a bill is waiting; mic button in the Genie panel; test_spoken_haan_before_any_bill_orders_nothing; voice-live 20/20 | — (26 Dec, approved: a bare yes or haan with no bill waiting is acknowledged and starts nothing, typed or spoken; a yes to a numbered question asks which one; labelled mock reruns dev 53/53, held-out 23/25, fingerprint 70d4fdd5ce7da822) |
| D5 Rain mode | built | services/rain.py ("it is raining" report for 3 h, or live weather when enabled); rain speed 14 km/h instead of 20 in every ETA (search, menu, cart, preview, order, tracking); migration 0013 (users.rain_until, orders.rain); PUT /api/me/rain; home banner and cart line "Same bill, no rain fee"; test_rain.py (4), rain-live 20/20 (R001 59 to 76 min top of range) | Rain heads-up notification trigger (Batch E) |
| Split bill | built (in the group room) | Per-person split with UPI request links (Batch C) | A split for a solo order is not built |

## Batch E: notifications (plus the round 2 phone OTP)

| Type | Template | Triggered | Left to do |
|---|---|---|---|
| order lifecycle (placed to delivered, cancelled) | yes | yes (computed on read) | — |
| welcome, AI action receipt | yes | yes | — |
| honest delay with reason | yes | **no** | Trigger from delivery.delay_reason |
| security alert (new client) | yes | yes | users.connect_client sends it with a link to Connected apps (revoke there); test_connect_client_scopes_alert_and_last_action |
| group activity | yes | yes | services/groups.join notifies the host (group_order_activity, deep link /group/<code>) |
| safety alert, fair price alert, rain heads-up, budget nudge, weekly summary | yes | **no** | Triggers; weekly summary with "generate now" |
| tones, quiet hours, promo cap, reason stored, one-tap unsubscribe | built | — | notifications/rules.py; test_notify.py, test_notifications.py |
| Phone number (free mode) and judges' phone sign-in | built | services/phone_auth.py, migration 0011; sign-up field and the /phone step save a number as "not verified" with one honest line and no code screen (owner test, 25 Dec); only the judges' test number signs in by phone, with its published code; profile "Not verified" badge with an explanation; order page "The delivery partner calls ..."; every code screen: where the code went, "Resend code" after 30 s, "Wrong ...? Change it", dev outbox link locally; test_phone.py, entry-review 93/93, phone-live | A real SMS provider (Message Central, docs/SMS_OTP_OPTIONS.md) only if the owner adds a key; until then numbers stay "not verified" and phone sign-in is for the test number only |

## Batch F: startup proof

| Feature | Status | Evidence | Left to do |
|---|---|---|---|
| F1 Anakin market benchmark | partial | stub with cited fees in backend/data/market_benchmark.json, loader services/benchmark.py, explain_bill line | scripts/build_market_benchmark.py (runs only with ANAKIN_API_KEY, after your approval to spend credits) |
| F2 "What makes Twiggy different" | built (page) | /different: the honest bill next to the cited platform fee, safety in code, ask before act, proof, what is not built; linked from the footer ("Why Twiggy") and /about; batch-g-live, access-live | A home section in the first screen and a half is not built (the page is linked instead) |
| F3 Public eval dashboard | built | /evals | Refresh after the final runs |
| F4 Developer page | built | /developers | Check the tool list includes any new tools |
| F5 Public roadmap | built | /roadmap (Wave 3 "planned, not built"); group order moved out on 25 Dec | Move items out as they are built |
| F6 README "Features" section | missing | — | Feature register mapped to screenshots and code |

## Core (unchanged, all built)

M1 to M6, G1 streaming and the tool trace, G2 "your usual", G3 SSE tracking, the payments test mode, the PWA, the delivery experience and the comic design system are built and checked. The latest results are in the comic check run (see the review message).

## Batch G: Swiggy-review items (checked in code, 25 Dec)

Benchmarks only: nothing is copied (screens, copy, colours or logos). "Quick" means about 1 hour or less. Quick items are built only after D5, and only if time allows before the 26 Dec 4 PM freeze.

| Item | Status | Where | Quick? |
|---|---|---|---|
| Bottom navigation (mobile) | built | app-shell.tsx (Home, Search, Genie, Cart, Profile) | — |
| Sticky chips | built | /restaurants filter and sort bar; restaurant page menu category chips (both `sticky top-(--header-h)`) | — |
| Top picks | built | home rails (Safe picks, collections' top picks, Best value, Fastest, Protein forward, Late night) | — |
| Tabs | partial | restaurant page menu categories (sticky chips); What the AI did has tabs. No Delivery/Dining style top tabs (not a Twiggy feature) | — |
| Favourites | partial | saved carts (eatlists) in Profile, Favourites; the heart for a favourite restaurant is skipped (owner decision, 26 Dec) | yes |
| Live order pill | built (26 Dec) | components/twiggy/live-order-pill.tsx: an active order shows status, restaurant, ETA and "Track" above the cart bar; hidden on its own order page; batch-g-live | — |
| Header ETA | not built | the header shows the address, not "delivery in N min" (left out by owner decision) | yes |
| Rotating search hints | built (26 Dec, home) | lib/use-rotating-hint.ts: dataset dishes every 3 s, paused on focus or text, still under reduced motion; batch-g-live. /restaurants keeps its fixed placeholder | — |
| Veg toggle | built (26 Dec) | the /restaurants Veg chip already existed; the restaurant menu now has a "Veg only" switch for non-veg and eggetarian profiles (display filter, safety checks unchanged); batch-g-live | — |
| "Because you viewed" | skipped (owner decision, 26 Dec) | no viewing history is kept | no (needs storage and ranking) |
| Floating search | skipped (owner decision, 26 Dec) | search sits in the page and the header | yes |
| Seasonal theme | skipped (owner decision, 26 Dec) | — | no (art needed) |

# Twiggy privacy policy

Last updated: 30 December 2026

Twiggy was built for India AI Open Round 2. Restaurants, menus and riders come from a fixed
dataset, no kitchen receives your order, and online payment runs in Razorpay test mode, so no money is charged. This
policy describes what the Twiggy code stores and sends, and nothing else.

Questions or requests: **suchitayerramsetty999@gmail.com**

## What Twiggy stores, and why

| What | Why |
|---|---|
| Your email, name and password. The password is stored only as an argon2id hash. | To sign you in and to send you sign-in codes. |
| Your phone number, if you add it. It is marked "not verified": Twiggy sends no text messages. | It is copied onto each order as the number the rider would call. |
| Your Food Safety Passport: diet, allergies and spice tolerance. | To block dishes that break your diet or contain your allergens, in every search, cart, preview and order. |
| Your city, delivery address and map point (latitude and longitude), plus any saved addresses (flat, building, street, landmark, pincode, label) and how each point was found (GPS, search or map). | To work out delivery time, the delivery fee and whether Twiggy delivers to you. |
| Your usual budget and daily spending cap. | To ask you again before a large order. |
| Your cart, kitchen requests (spice level, cooking note), order previews and orders: items, bill, delivery address and phone copied at order time, delivery instructions, gate note, scheduled time, tip, ratings and comments, cancellation reason and refund. | To place, deliver, track, bill and refund orders, and to show Your orders. |
| Issue reports (type and your note) and saved eatlists (named carts). | To handle a problem with an order; to reorder a list you saved. |
| An activity log ("What the AI did"): each action taken by you, by Genie or by an assistant you connected, with a short summary of its inputs and its outcome. | So you can see and check everything done on your account. |
| Your Genie conversations and their state. | So a chat can continue where you left it. |
| Genie usage records: provider, model, token counts, cost, response time and a salted hash of your IP address (not the IP itself). | To keep within the daily spending budget and per-network limits. |
| Notifications, your notification settings and, if you allow push, your browser's push address and user agent. | To send order updates on the channels you chose. |
| Group orders: the room title, the host's UPI id if given, each member's display name, diet, allergens and picks. A member's key is stored only as a hash. | So everyone in the room orders food that is safe for them. |
| Payment records: Razorpay order and payment ids, amount, status and refund id. Never card or UPI details. | To match a test payment to its order and refund it if you cancel. |
| Security records: sign-in attempts (IP address, a hash of the email, success or failure), email codes and links (hashes only), sign-in and assistant keys (hashes only, with the assistant's name and when it was last used). | Rate limits, lockouts after repeated failures, and the list of assistants you connected. |
| A rain report, when you say it is raining where you are (it lasts 3 hours). | Longer, honest delivery times. |

## What your browser keeps

Twiggy's code sets no cookies and uses no advertising or analytics trackers. In your browser's own storage it keeps:

- `twiggy.token`: your sign-in key, until you log out.
- `twiggy.answers`: your diet, allergies and city from the first screen, until your account holds them.
- `twiggy.group.<code>`: your member key for a group room you joined.
- `twiggy.genie.conv`: the id of your current Genie chat, for this tab only.
- `twiggy-rain-offer-not-now`: that you dismissed the rain mode offer, for this tab only.

The installed app (service worker) also caches Twiggy's own food photos, icons and offline page.

## Who else receives data

Twiggy does not sell your data or show ads. These services receive only what is listed here:

| Service | What it receives | When |
|---|---|---|
| Vercel (website), Render (API, Singapore) and Neon (database, Singapore) | Everything above, as the services that host and store it, plus standard request logs such as IP address and the address of the page or API requested. | Always. |
| Groq, then Anthropic (Claude Haiku 5.5), then OpenRouter as a backup | Your Genie messages and the recent conversation, your city, diet, allergens, usual budget, delivery address and current cart, and the results of the Twiggy tools Genie uses in that turn (restaurants, menus, cart, bill, order). Never your name, email, phone or password. | Only when you chat with Genie. One provider handles each request; the next one is used only if the previous one is unavailable or over its limit. |
| Brevo (or Resend, if the server is set up with it instead) | Your email address and the message: sign-in and verification codes, magic links, password reset links and, if you turned on email notifications, order updates. | When an email is sent. |
| Your browser's push service (for example Google, Mozilla or Apple) | An encrypted notification it cannot read, sent to the push address your browser created. | Only if you allowed push notifications. |
| Razorpay (test mode) | The order amount and preview id; the checkout is prefilled with your name, email and phone. Card or UPI details are entered on Razorpay's own checkout and never reach Twiggy. A refund request if you cancel a paid order. | Only if you choose Pay online. Pay on delivery sends nothing to Razorpay. |
| OpenStreetMap Nominatim | The address text you typed, or the map point you chose or your current location, sent by our server without your name or email. Answers are cached. | When you search for an address or use your current location, and only if the server has address lookup turned on. |
| OpenStreetMap map tiles | Your browser loads map images directly, so the tile server sees your IP address and the map area shown. | On the address map and the order tracking map. |
| Open-Meteo | The latitude and longitude of your delivery location, sent by our server without your name or email; one answer per area is cached for 10 minutes. | When live weather is on (it is on the live site), to offer rain mode and for comfort-food suggestions. |
| Unsplash | Your browser loads some food photos directly from Unsplash, which sees your IP address. | When those photos are shown. |
| Your browser's speech service | Your voice, if you tap the microphone. Twiggy uses the browser's built-in speech recognition and receives only the text. | Only when you use voice input. |
| Assistants you connect yourself (for example Claude Desktop) | What Twiggy's tools return to them, within the permissions you granted. | Until you revoke their key. |

## Incognito orders

An order placed with incognito on is still stored, because it has to be delivered, tracked, billed and possibly
refunded. It is left out of Your orders and order history, out of "your usual" and taste memory, and out of what
Genie can look up. The actions that led to it are marked private in the activity log: they appear only in the log's
private view, not in the normal one.

## Your choices and deleting data

What you can do yourself today:

- Change your name, diet, allergies, spice tolerance, city, address and budget in your profile.
- Delete any saved address.
- Turn taste memory off, or erase it. Erasing makes "your usual" forget every order placed before now; the orders themselves are kept for bills and refunds.
- Place an order incognito.
- Choose notification channels, quiet hours and tone, turn off individual notification types, and turn push off, which deletes your push subscriptions.
- See every action in "What the AI did", and revoke any assistant's key.
- Clear your cart, and remove items or members in a group room.
- Log out, which ends that session's key on the server.

There is no self-service button yet to delete your whole account or to download a copy of your data. To ask for
either, write to suchitayerramsetty999@gmail.com.

## How long data is kept

Twiggy has no automatic deletion schedule: what is stored stays in the database until it is deleted. Some things stop
working on their own: email codes after 10 minutes, reset links after 15 minutes, preview ids after 10 minutes, web
sign-in keys after 30 days, and group rooms close 2 hours after they open.

The sample account on the login page is shared by everyone who uses it, and it is restored when the server restarts.
Do not put anything personal in it.

## Security

Passwords, sign-in keys, email codes and delivery handover codes are stored only as hashes. Diet and allergy rules
are enforced by the server, not by the AI. Sign-in attempts are rate limited, and repeated failures lock the account
for 15 minutes.

## Changes

If this policy changes, the date at the top changes with it.

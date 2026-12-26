# Twiggy API reference: the eval token, MCP, REST and Genie

Moved here from the README (26 Dec) so the README stays short; nothing was removed. The architecture is in
[ARCHITECTURE.md](../ARCHITECTURE.md).

## Get a test token (required contract)

```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
# -> {"token": "tw_..."}
```

Each call creates a fresh user at the city centre, with `read` and `order` scopes.
- **diet:** `veg` | `jain` | `eggetarian` | `nonveg`
- **allergens:** any of `dairy, gluten, soy, peanut, tree_nut, egg, shellfish, fish`. `nuts` means peanut + tree_nut. Food words in English and Indian languages map onto the same set (for example `kaju`, `jeedipappu`, `palli`, `moongphali`, `paneer`, `ghee`, `dahi`, `perugu`, `maida`, `anda`, `jhinga`, `machli`; full list in `backend/app/services/safety.py`, 45 trap tests in `backend/tests/test_allergen_words.py`). Allergens the dataset does not record (sesame/til, mustard, coconut, gelatin) are refused with "not tracked", never silently accepted.
- **city:** Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune. The user only gets delivery from restaurants in this city, within 12 km.

Use the same token for REST (`Authorization: Bearer <token>`) and as the MCP bearer token.

## Twiggy MCP

- **Endpoint:** `http://localhost:8000/mcp`. Streamable HTTP, stateless, JSON responses.
- **Auth:** every request needs `Authorization: Bearer <token>`. Without a valid token the endpoint answers HTTP 401.
- **Scopes:**
  - `read`: search, menu, view_cart, track, explain_bill, suggest_for_mood
  - `order`: add_to_cart, update_cart_item, preview, place, cancel, report_issue

| Tool | What it does |
|---|---|
| `search_restaurants` | Search in the user's city, already filtered for diet and allergens. Filters: `max_total` (the final total, including delivery and GST), `max_eta`, `query`, `cuisine`, `min_rating`, `mode`. |
| `get_menu` | A menu annotated per dish: safe or not and why, allergens listed by the restaurant, "may contain (from dish name)", and the total if ordered alone. |
| `add_to_cart` | Adds a dish only if it is safe and deliverable. Otherwise it returns a structured refusal with 3 safe alternatives. |
| `view_cart` | The cart with the honest bill and a spend check. |
| `preview_order` | The bill, ETA and address, plus a `confirmation_id` (single use, 10 minutes). |
| `place_order` | Takes **only** `confirmation_id` (+ `acknowledge_high_value`). No address, items or prices. |
| `track_order` | Status computed on read, timeline, ETA range, rider position. |
| `cancel_order` | Allowed before the rider picks the order up. Returns the refund. |
| `update_cart_item`, `explain_bill`, `report_issue` | Extras. |
| `suggest_for_mood` | Extra, read only: up to 3 safe picks for a mood (comfort, light, protein, hurry, budget, late) within the user's `max_total` and `max_eta`, or, late at night where nothing is open past midnight, the 3 safe places that open earliest. Genie calls it for a request that is only a mood. |

Errors are MCP tool errors (`isError: true`) whose structured content is:

```json
{"error": {"code": "ALLERGEN_CONFLICT", "message": "...", "details": {}, "alternatives": [], "next_step": "..."}}
```

The error codes the agent should handle:

| Code | When | What to do |
|---|---|---|
| `ASK_USER_AGAIN` | The order is above Rs 2000, above the user's budget or above the daily cap | Ask the user once more; if they agree, call place_order with `acknowledge_high_value: true` |
| `CONFIRMATION_INVALID`, `CONFIRMATION_EXPIRED` | The confirmation id is missing, fake or expired | Preview again |
| `CART_CHANGED`, `PRICE_CHANGED` | The cart or a price changed since the preview | Preview again and show the user the new bill |
| `ALLERGEN_CONFLICT`, `DIET_CONFLICT` | The dish is unsafe for this user | Offer one of the alternatives in the error |
| `RESTAURANT_CLOSED`, `OUTSIDE_DELIVERY_AREA` | The restaurant cannot take this order | Offer one of the alternatives in the error |
| `CANCEL_NOT_ALLOWED` | The rider has already picked the order up | Offer report_issue instead |

Restaurant text is marked as untrusted data. `injection_flagged: true` means instruction-like text was removed from it.

### Example calls with curl (raw JSON-RPC)

```bash
TOKEN=tw_...   # from /api/eval/token
curl -s -X POST http://localhost:8000/mcp \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"search_restaurants","arguments":{"query":"dosa","max_total":300}}}'
```

Other calls use the same request with a different `params`:

```json
{"name":"add_to_cart","arguments":{"dish_id":"D0009","quantity":1}}
{"name":"preview_order","arguments":{}}
{"name":"place_order","arguments":{"confirmation_id":"cnf_..."}}
{"name":"track_order","arguments":{"order_id":"TW-..."}}
{"name":"cancel_order","arguments":{"order_id":"TW-...","reason":"changed my mind"}}
```

### MCP Inspector

```bash
npx @modelcontextprotocol/inspector
```

1. Set the transport to **Streamable HTTP** and the URL to `http://localhost:8000/mcp`.
2. In Authentication, add the header `Authorization` with the value `Bearer tw_...`.
3. Click **Connect**, then **List Tools**.

### Claude Desktop (through mcp-remote)

Edit `claude_desktop_config.json` (Settings > Developer > Edit Config):

```json
{
  "mcpServers": {
    "twiggy": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "http://localhost:8000/mcp", "--header", "Authorization:${TWIGGY_AUTH}"],
      "env": { "TWIGGY_AUTH": "Bearer tw_your_token_here" }
    }
  }
}
```

The header is written without a space after the colon, and the token goes in `env`. This avoids an argument-escaping problem that Claude Desktop has on Windows. For the deployed server, replace the URL with `https://<backend-host>/mcp`.

### Smoke test

With a server running, this script calls every tool and the traps through the official MCP client. It prints PASS or FAIL per step and never prints the token:

```powershell
backend\.venv\Scripts\python scripts\mcp_smoke.py http://127.0.0.1:8000
```

## REST endpoints

| Method | Path | Scope |
|---|---|---|
| POST | /api/eval/token | none |
| POST | /api/auth/signup (`{"email","password","name"}`; emails a 6 digit verification code), /api/auth/login | none |
| POST | /api/auth/logout (revokes this session's token) | the session token |
| POST | /api/auth/email/verify/request, /api/auth/email/verify (`{"code"}`) | read |
| POST | /api/auth/otp/request (`{"email"}`: a code and a one-tap link), /api/auth/otp/verify (`{"email","code"}`), /api/auth/magic (`{"token"}`) | none |
| POST | /api/auth/password/forgot (`{"email"}`), /api/auth/password/reset (`{"token","password"}`) | none |
| GET | /api/dev/mailbox?email= (development only; 404 when APP_ENV=production) | none |
| GET, PATCH | /api/me (name, email, member since, the Food Safety Passport, saved addresses, delivery ETA to the default address) | read |
| GET, POST | /api/me/addresses (flat, building, street, landmark, pincode, label home/work/other, lat/lng; inside our 6 cities and the 12.5 km radius, else `UNSUPPORTED_CITY` / `OUTSIDE_SERVICE_AREA`) | read / order |
| PUT, DELETE | /api/me/addresses/{id}; POST /api/me/addresses/{id}/default | order |
| GET | /api/geo/reverse?lat=&lng=, /api/geo/search?q=&city= (Nominatim through our backend, cached, 1 request a second; offline places without a user agent; 30 a minute per user) | read |
| POST | /api/me/push-prompt (`{"answer": "accepted"\|"declined"}`; recorded once: the push question is asked once per account) | read |
| GET | /api/me/audit (`?view=private` shows incognito activity) | read |
| GET, DELETE | /api/me/tokens, /api/me/tokens/{id} (assistant permissions; needs your own login or eval token) | read |
| GET, PATCH | /api/me/notification-prefs (tone, quiet hours, daily cap, per-type unsubscribe, `email_essentials`) | read |
| GET | /api/notifications (newest first, each with its reason), POST /api/notifications/read | read |
| GET | /api/push/key; POST, DELETE /api/push/subscribe (web push, VAPID) | none / read |
| GET | /api/restaurants (POST /api/restaurants/search for group members) | read |
| GET, POST | /api/restaurants/{id}/menu | read |
| GET | /api/cart | read |
| POST | /api/cart/items | order |
| PATCH | /api/cart/items/{dish_id} | order |
| DELETE | /api/cart | order |
| POST | /api/orders/preview (optional: `incognito`, `contactless`, `delivery_instructions` of leave_at_door / no_bell / call_on_arrival) | order |
| POST | /api/orders (`{"confirmation_id", "acknowledge_high_value"}`) | order |
| GET | /api/orders, /api/orders/{id} | read |
| POST | /api/orders/{id}/cancel, /api/orders/{id}/issues | order |
| GET | /api/orders/{id}/allergy-card, /api/orders/{id}/replay | read |
| GET | /api/orders/{id}/stream (SSE live tracking: `update` events with status, stage, rider position, ETA; then `end`) | read |
| POST | /api/orders/{id}/handover (`{"otp": "1234"}`, simulated rider app), /rating, /tip (after delivery) | order |
| POST | /api/orders/{id}/chat (rider chat with automated replies; the rider is fictional) | read |
| POST | /api/orders/{id}/reorder (refills the cart; every dish re-checked) | order |
| POST | /api/genie/chat (SSE; `{"message", "conversation_id"?, "action": "confirm"?}`) | order |
| GET | /api/genie/conversations/{id}, /api/genie/conversations/{id}/updates (SSE order updates for the chat) | read |
| GET | /api/orders/{id}/invoice.pdf (order receipt with the GST breakup, not a tax invoice) | read |
| GET | /api/payments/config (test mode on or off, public key id; never the secret) | none |
| POST | /api/payments/order (`{"confirmation_id", "acknowledge_high_value"}`: runs place_order's checks, then a Razorpay test order for exactly the final total), /api/payments/verify | order |
| POST | /api/payments/webhook (Razorpay; HMAC signature checked, duplicate events ignored) | none |
| GET | /api/bill/explain (`order_id` or `confirmation_id`, `language=en\|hinglish`) | read |
| GET, POST | /api/eatlists, POST /api/eatlists/{name}/reorder | read / order |
| GET | /api/health, /api/meta | none |

## Genie

`POST /api/genie/chat` streams Server-Sent Events. The body is `{"message": "...", "conversation_id": "..."}`, or `{"action": "confirm"}` for the Confirm button. The events are:
- `meta`: the conversation id and the model
- `token`: reply text, streamed
- `tool_call` and `tool_result`: the visible trace, including blocked calls and the reason
- `ask`: one question with 2 to 4 options
- `preview`: the bill card
- `order`
- `done`: latency, tool calls, tokens and cost

Genie talks to Twiggy only through `/mcp`, with a short-lived token of the user's. Asking versus acting, and the confirmation gate, are decided in code: Genie places an order only after a preview from an earlier turn and an explicit yes ("yes", "haan", "confirm", "place it"); "ok" and "sure" don't count. See [ARCHITECTURE.md](../ARCHITECTURE.md#genie-agent-built-day-3).

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/eval/token -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":800}' | python -c "import sys,json;print(json.load(sys.stdin)['token'])")
curl -N -X POST http://localhost:8000/api/genie/chat -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"message":"one mysore masala dosa"}'
```

Without any LLM key (`GROQ_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`), Genie says its AI is switched off. The clarify and confirm stages still work, because they are code.

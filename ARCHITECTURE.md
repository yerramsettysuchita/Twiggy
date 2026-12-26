# Twiggy Genie architecture

How Twiggy is built, and why. The README has the judge's view; this file has the engine. Everything described here
is built and tested unless it says otherwise.

**Contents:** [One engine, three surfaces](#one-engine-three-surfaces) · [Request flow](#request-flow) ·
[Data model](#data-model) · [MCP layer](#mcp-layer) · [Genie](#genie) · [Guardrails](#guardrails) ·
[Order simulator](#order-simulator-and-delivery) · [Payments and webhooks](#payments-and-webhooks) ·
[Deployment](#deployment) · [Observability](#observability) · [Trade-offs](#trade-offs) · [Code layout](#code-layout)

## One engine, three surfaces

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontFamily':'Inter, -apple-system, Segoe UI, Helvetica, Arial, sans-serif','fontSize':'15px','background':'#FBF6EC','primaryColor':'#FFF4EE','primaryTextColor':'#2B2118','primaryBorderColor':'#C4420E','secondaryColor':'#F3EADB','tertiaryColor':'#FBF6EC','lineColor':'#8A7A69','textColor':'#2B2118','clusterBkg':'#FBF6EC','clusterBorder':'#E8DDCB','titleColor':'#2B2118','edgeLabelBackground':'#FBF6EC','actorBkg':'#FFF4EE','actorBorder':'#C4420E','actorTextColor':'#2B2118','actorLineColor':'#8A7A69','signalColor':'#6A5A49','signalTextColor':'#2B2118','labelBoxBkgColor':'#F3EADB','labelBoxBorderColor':'#C4420E','labelTextColor':'#2B2118','loopTextColor':'#2B2118','noteBkgColor':'#F3EADB','noteBorderColor':'#E8DDCB','noteTextColor':'#2B2118','activationBkgColor':'#F3EADB','sequenceNumberColor':'#FFFFFF','transitionColor':'#8A7A69','transitionLabelColor':'#2B2118','stateLabelColor':'#2B2118','relationColor':'#8A7A69','relationLabelBackground':'#FBF6EC','relationLabelColor':'#2B2118','attributeBackgroundColorOdd':'#FFFFFF','attributeBackgroundColorEven':'#FBF6EC','xyChart':{'backgroundColor':'#FBF6EC','titleColor':'#2B2118','xAxisLabelColor':'#6A5A49','yAxisLabelColor':'#6A5A49','xAxisTitleColor':'#6A5A49','yAxisTitleColor':'#6A5A49','xAxisLineColor':'#E8DDCB','yAxisLineColor':'#E8DDCB','xAxisTickColor':'#E8DDCB','yAxisTickColor':'#E8DDCB','plotColorPalette':'#C4420E'}}}}%%
flowchart LR
    subgraph Clients
        W["Web storefront<br/>Next.js PWA on Vercel"]
        G["Genie chat panel"]
        M["Any MCP client<br/>Claude Desktop, Inspector, hidden tests"]
    end
    subgraph Backend["FastAPI app, one process"]
        REST["REST /api"]
        MCP["MCP server /mcp<br/>Streamable HTTP, bearer gate"]
        AG["Genie agent<br/>an MCP client of our own /mcp"]
        AUTH["Bearer auth + scopes"]
        SVC[["Commerce services<br/>every guardrail lives here"]]
    end
    DB[("Postgres on Neon<br/>SQLite locally and in tests")]
    LLM["Groq, then Claude Haiku 5.5,<br/>then OpenRouter"]
    W --> REST
    G -- "POST /api/genie/chat (SSE)" --> AG
    AG -- "MCP tools, per-turn token" --> MCP
    M --> MCP
    REST --> AUTH
    MCP --> AUTH
    AUTH --> SVC
    SVC --> DB
    AG --> LLM
    classDef core fill:#C4420E,stroke:#9A3409,color:#FFFFFF
    classDef muted fill:#F3EADB,stroke:#E8DDCB,color:#2B2118
    class SVC core
    class DB,LLM muted
```

The rule that shapes everything: **REST, MCP and Genie call the same service functions, and every guardrail is
inside those functions.** A prompt can ask a model to behave; only code can make misbehaving impossible. Genie is
deliberately an MCP *client* of our own server, so the agent gets exactly the guarantees Claude Desktop or the hidden
tests get, and it never imports a service.

## Request flow

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontFamily':'Inter, -apple-system, Segoe UI, Helvetica, Arial, sans-serif','fontSize':'15px','background':'#FBF6EC','primaryColor':'#FFF4EE','primaryTextColor':'#2B2118','primaryBorderColor':'#C4420E','secondaryColor':'#F3EADB','tertiaryColor':'#FBF6EC','lineColor':'#8A7A69','textColor':'#2B2118','clusterBkg':'#FBF6EC','clusterBorder':'#E8DDCB','titleColor':'#2B2118','edgeLabelBackground':'#FBF6EC','actorBkg':'#FFF4EE','actorBorder':'#C4420E','actorTextColor':'#2B2118','actorLineColor':'#8A7A69','signalColor':'#6A5A49','signalTextColor':'#2B2118','labelBoxBkgColor':'#F3EADB','labelBoxBorderColor':'#C4420E','labelTextColor':'#2B2118','loopTextColor':'#2B2118','noteBkgColor':'#F3EADB','noteBorderColor':'#E8DDCB','noteTextColor':'#2B2118','activationBkgColor':'#F3EADB','sequenceNumberColor':'#FFFFFF','transitionColor':'#8A7A69','transitionLabelColor':'#2B2118','stateLabelColor':'#2B2118','relationColor':'#8A7A69','relationLabelBackground':'#FBF6EC','relationLabelColor':'#2B2118','attributeBackgroundColorOdd':'#FFFFFF','attributeBackgroundColorEven':'#FBF6EC','xyChart':{'backgroundColor':'#FBF6EC','titleColor':'#2B2118','xAxisLabelColor':'#6A5A49','yAxisLabelColor':'#6A5A49','xAxisTitleColor':'#6A5A49','yAxisTitleColor':'#6A5A49','xAxisLineColor':'#E8DDCB','yAxisLineColor':'#E8DDCB','xAxisTickColor':'#E8DDCB','yAxisTickColor':'#E8DDCB','plotColorPalette':'#C4420E'}}}}%%
sequenceDiagram
    participant C as Client (web, MCP or Genie)
    participant R as REST route or MCP tool (thin)
    participant A as Auth
    participant S as Service function
    participant D as Database
    rect rgb(251, 246, 236)
    C->>R: add_to_cart(dish_id) with Authorization: Bearer tw_...
    R->>A: token
    A->>D: look up HMAC-SHA256(token): expiry, revoked, scope "order"
    A-->>R: Ctx(user, db, actor = web | mcp | genie)
    R->>S: cart.add_to_cart(ctx, input)
    S->>D: dish, restaurant
    S->>S: diet + allergens (listed + dish-name keywords), is_open, delivery area, one restaurant per cart
    alt refused
        S->>D: audit event (blocked, reason)
        S-->>C: {code, message, alternatives[3], next_step}
    else allowed
        S->>D: cart item, cart.version + 1, audit event
        S-->>C: cart with the honest bill, ETA range, spend check
    end
    end
```

The preview-to-place flow, with every failure path, is in the README
([An order with a confirmation id](README.md#an-order-with-a-confirmation-id)).

## Data model

26 tables, portable column types (SQLite in tests, Postgres in production), migrations in `backend/alembic`
(head `0015`). Every cart, order, confirmation, audit event, conversation and token row carries a `user_id`.

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontFamily':'Inter, -apple-system, Segoe UI, Helvetica, Arial, sans-serif','fontSize':'15px','background':'#FBF6EC','primaryColor':'#FFF4EE','primaryTextColor':'#2B2118','primaryBorderColor':'#C4420E','secondaryColor':'#F3EADB','tertiaryColor':'#FBF6EC','lineColor':'#8A7A69','textColor':'#2B2118','clusterBkg':'#FBF6EC','clusterBorder':'#E8DDCB','titleColor':'#2B2118','edgeLabelBackground':'#FBF6EC','actorBkg':'#FFF4EE','actorBorder':'#C4420E','actorTextColor':'#2B2118','actorLineColor':'#8A7A69','signalColor':'#6A5A49','signalTextColor':'#2B2118','labelBoxBkgColor':'#F3EADB','labelBoxBorderColor':'#C4420E','labelTextColor':'#2B2118','loopTextColor':'#2B2118','noteBkgColor':'#F3EADB','noteBorderColor':'#E8DDCB','noteTextColor':'#2B2118','activationBkgColor':'#F3EADB','sequenceNumberColor':'#FFFFFF','transitionColor':'#8A7A69','transitionLabelColor':'#2B2118','stateLabelColor':'#2B2118','relationColor':'#8A7A69','relationLabelBackground':'#FBF6EC','relationLabelColor':'#2B2118','attributeBackgroundColorOdd':'#FFFFFF','attributeBackgroundColorEven':'#FBF6EC','xyChart':{'backgroundColor':'#FBF6EC','titleColor':'#2B2118','xAxisLabelColor':'#6A5A49','yAxisLabelColor':'#6A5A49','xAxisTitleColor':'#6A5A49','yAxisTitleColor':'#6A5A49','xAxisLineColor':'#E8DDCB','yAxisLineColor':'#E8DDCB','xAxisTickColor':'#E8DDCB','yAxisTickColor':'#E8DDCB','plotColorPalette':'#C4420E'}}}}%%
erDiagram
    USERS {
        int id PK
        string email UK
        string diet
        json allergens
        string city
        float lat
        float lng
        int default_budget
        int daily_spend_cap
        bool is_eval
    }
    RESTAURANTS {
        string id PK "R001..R120"
        string cuisine
        bool is_open
        string open_hours
        string description "untrusted"
    }
    DISHES {
        string id PK "D0001..D3000"
        string restaurant_id FK
        string veg_type
        bool jain_friendly
        json allergens
        int price
        int spice_level
    }
    CARTS {
        int id PK
        int user_id FK "unique: one cart per user"
        string restaurant_id FK
        int version
    }
    CART_ITEMS {
        int id PK
        int cart_id FK
        string dish_id FK
        int quantity
    }
    CONFIRMATIONS {
        string id PK "cnf_..."
        int user_id FK
        string cart_hash
        int total
        datetime expires_at
        datetime used_at
    }
    ORDERS {
        string id PK "TW-..."
        int user_id FK
        string confirmation_id FK "unique"
        int total
        string delivery_address "from the profile"
        datetime placed_at
        string otp_hash
    }
    ORDER_ITEMS {
        int id PK
        string order_id FK
        string dish_id FK
        int unit_price
        int quantity
    }
    AUDIT_EVENTS {
        int id PK
        int user_id FK
        string actor
        string tool
        string outcome
        string blocked_reason
    }
    AUTH_TOKENS {
        int id PK
        string token_hash UK
        int user_id FK
        string scopes
        string kind "session, eval, mcp, genie"
        datetime expires_at
    }
    PAYMENTS {
        string id PK
        string confirmation_id FK "unique"
        int amount
        string status
        string rzp_order_id UK
    }
    GENIE_CONVERSATIONS {
        string id PK
        int user_id FK
        json state "preview, limits, orders, pending question"
        json messages
    }
    USERS ||--o{ AUTH_TOKENS : holds
    USERS ||--|| CARTS : owns
    CARTS ||--o{ CART_ITEMS : contains
    RESTAURANTS ||--o{ DISHES : serves
    DISHES ||--o{ CART_ITEMS : "added as"
    USERS ||--o{ CONFIRMATIONS : previews
    CONFIRMATIONS ||--o| ORDERS : "becomes at most one"
    USERS ||--o{ ORDERS : places
    ORDERS ||--o{ ORDER_ITEMS : lists
    USERS ||--o{ AUDIT_EVENTS : "every call and block"
    CONFIRMATIONS ||--o| PAYMENTS : "paid once"
    USERS ||--o{ GENIE_CONVERSATIONS : chats
```

| Table | Holds | Key fields and constraints |
|---|---|---|
| `users` | The account and its Food Safety Passport | `email` unique, `phone` unique; `diet`, `allergens`, `city`, `lat`/`lng` (copied from the default address), `default_budget`, `daily_spend_cap`, `is_eval` |
| `addresses` | Saved delivery addresses | `user_id`; inside the 6 cities and 12.5 km of the centre, else refused |
| `auth_tokens` | Opaque bearer tokens | only `token_hash` (HMAC-SHA256 with the pepper) stored, unique; `scopes`, `kind`, `expires_at`, `revoked_at` |
| `restaurants` | The 120 dataset restaurants, unchanged | `id` R001..R120; `cuisine`; `is_open` (the ordering gate); `open_hours` (display only); `description` (untrusted) |
| `dishes` | The 3,000 dataset dishes, unchanged | `id` D0001..D3000; `veg_type`, `jain_friendly`, `allergens`, `price`, `spice_level` 0..5; derived `base_name`, `variant` |
| `carts`, `cart_items` | One cart per user, one restaurant per cart | `carts.user_id` unique; `version` bumps on every change (part of the cart hash) |
| `confirmations` | The preview a yes refers to | `cnf_...` id; `cart_hash`, `total`, `bill`; `expires_at` (+10 min); `used_at`; `order_id` |
| `orders`, `order_items` | Placed orders, with prices frozen | `confirmation_id` **unique** (one order per id, even under parallel calls); bill fields; address from the profile; `otp_hash` + salt; `payment_method` |
| `audit_events` | "What the AI did": every tool call and every block | `actor` (web, mcp, genie), `tool`, `outcome`, `blocked_reason`; `private` for incognito |
| `order_issues`, `eatlists` | Reported problems; saved carts | `user_id` on each |
| `email_codes`, `auth_attempts`, `dev_mailbox` | Email sign-in | only `code_hash`; attempts for rate limits and lockout; the dev outbox (off in production) |
| `notifications`, `notification_prefs`, `push_subscriptions` | In-app, push and email notifications | each notification stores its `reason`; `dedupe_key`; quiet hours, daily cap, per-type toggles |
| `genie_conversations`, `genie_turn_usage` | Genie's multi-turn state; per-turn LLM usage | `state` (preview, limits, orders, pending question); provider, model, tokens, `cost_usd` (the daily Claude budget reads this) |
| `payments`, `payment_events` | Razorpay test-mode payments | `confirmation_id` unique (one payment per bill); `rzp_order_id` unique; webhook `event_id` primary key (duplicates ignored) |
| `group_rooms`, `group_members`, `group_items` | Group orders by link | room `code`; members with their own diet and allergens; items flagged when unsafe for any member |

The dataset is loaded by an idempotent seed (`python -m app.seed`, upserts by id) from the committed folder
`backend/data/twiggy_genie_v1/`, whose files are never edited (SHA-256 in `backend/data/DATASET_MANIFEST.md`).

## MCP layer

- **Server:** the official MCP Python SDK, Streamable HTTP, **stateless** with JSON responses (no session to lose on
  a redeploy), mounted at `/mcp` in the same FastAPI app.
- **Auth:** `BearerGate` (ASGI) answers HTTP 401 with `WWW-Authenticate: Bearer` before the MCP layer when the token
  is missing or invalid. Each tool resolves the token again, checks its scope (`read` or `order`) and builds the
  same `Ctx` the REST routes use.
- **Tools:** the 8 required (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`,
  `place_order`, `track_order`, `cancel_order`) plus 8 extras (`update_cart_item`, `explain_bill`, `report_issue`,
  `order_history`, `suggest_for_mood`, `list_eatlists`, `save_eatlist`, `reorder_eatlist`). Each has a typed input (Pydantic fields described for the
  model), a typed output schema and annotations (read-only, destructive, idempotent). The schemas are frozen in
  `backend/tests/mcp_contract.json`; `test_mcp_schema_freeze.py` fails on any unannounced change.
- **Errors:** a refusal is an MCP tool error whose structured content is
  `{"error": {"code", "message", "details", "alternatives", "next_step"}}`, so an agent recovers without parsing prose.
- **The confirmation gate:** `place_order` accepts only `confirmation_id` and `acknowledge_high_value`; extra fields
  are rejected, so a call without the id fails the input schema before any code runs.
- **Transport security:** Host and Origin checks (DNS-rebinding protection) on in production; allowed hosts are
  `MCP_ALLOWED_HOSTS` plus the host of `BACKEND_PUBLIC_URL`.
- **Never exposed to MCP:** the delivery code, restaurant descriptions in raw form, other users' data.

## Genie

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontFamily':'Inter, -apple-system, Segoe UI, Helvetica, Arial, sans-serif','fontSize':'15px','background':'#FBF6EC','primaryColor':'#FFF4EE','primaryTextColor':'#2B2118','primaryBorderColor':'#C4420E','secondaryColor':'#F3EADB','tertiaryColor':'#FBF6EC','lineColor':'#8A7A69','textColor':'#2B2118','clusterBkg':'#FBF6EC','clusterBorder':'#E8DDCB','titleColor':'#2B2118','edgeLabelBackground':'#FBF6EC','actorBkg':'#FFF4EE','actorBorder':'#C4420E','actorTextColor':'#2B2118','actorLineColor':'#8A7A69','signalColor':'#6A5A49','signalTextColor':'#2B2118','labelBoxBkgColor':'#F3EADB','labelBoxBorderColor':'#C4420E','labelTextColor':'#2B2118','loopTextColor':'#2B2118','noteBkgColor':'#F3EADB','noteBorderColor':'#E8DDCB','noteTextColor':'#2B2118','activationBkgColor':'#F3EADB','sequenceNumberColor':'#FFFFFF','transitionColor':'#8A7A69','transitionLabelColor':'#2B2118','stateLabelColor':'#2B2118','relationColor':'#8A7A69','relationLabelBackground':'#FBF6EC','relationLabelColor':'#2B2118','attributeBackgroundColorOdd':'#FFFFFF','attributeBackgroundColorEven':'#FBF6EC','xyChart':{'backgroundColor':'#FBF6EC','titleColor':'#2B2118','xAxisLabelColor':'#6A5A49','yAxisLabelColor':'#6A5A49','xAxisTitleColor':'#6A5A49','yAxisTitleColor':'#6A5A49','xAxisLineColor':'#E8DDCB','yAxisLineColor':'#E8DDCB','xAxisTickColor':'#E8DDCB','yAxisTickColor':'#E8DDCB','plotColorPalette':'#C4420E'}}}}%%
sequenceDiagram
    participant U as User (chat panel)
    participant R as POST /api/genie/chat (SSE)
    participant G as Genie turn (agent/genie.py)
    participant L as LLM chain
    participant M as Twiggy /mcp
    rect rgb(251, 246, 236)
    U->>R: message or action=confirm
    R->>G: run_turn(state, profile), per-turn token
    alt explicit yes and a bill from an earlier turn
        G->>M: place_order(confirmation_id)
    else ambiguous
        G-->>U: ONE question, 2 to 4 options (no LLM)
    else act
        loop up to GENIE_MAX_STEPS (10)
            G->>L: messages + tools (streamed)
            L-->>G: text and tool calls
            G->>G: gate: block place_order, pin the city, inject the user's limits
            G->>M: allowed tool call
            M-->>G: result, compacted (no restaurant descriptions)
        end
        G-->>U: bill card + Confirm
    end
    G-->>U: done (latency, tool calls, tokens, cost)
    end
```

- **Loop:** confirm, clarify, act (gated), wrap up; the order is fixed in code (`agent/genie.py`, text rules in
  `agent/rules.py`). The decision rules are in the README ([How Genie decides](README.md#how-genie-decides-to-ask-or-act)).
- **Tools:** the MCP tools plus two local ones (`ask_user`, `suggest_swap`).
- **State:** history, cart summary, waiting bill, pending question, the user's limits ("under 300", "in 30 minutes",
  kept for the whole conversation), orders and blocked attempts, stored per conversation.
- **Provider chain** (`agent/llm.py`, `agent/anthropic_llm.py`): Groq (gpt-oss-120b, free tier) first; Claude Haiku
  5.5 within `LLM_DAILY_BUDGET_USD`; OpenRouter as the reserve. A short Groq 429 is waited out (up to 15 s); a long one
  (the daily quota) hands over at once and Groq is skipped until it frees up. A provider without a key is skipped.
  Without any key, Genie says its AI is off; clarify and confirm still work, because they are code.
- **Fingerprint:** a hash of `backend/app/agent/*.py` and `evals/checks.py`, recorded in every eval result at the
  start of the run. The shipped Genie is `70d4fdd5ce7da822`; any later change means a labelled rerun.
- **Mock brain** (`agent/mock_brain.py`): a deterministic rule-based "model" for CI and free eval runs.

## Guardrails

| Guardrail | Where |
|---|---|
| Never add a dish with the user's allergen: listed allergens, dish-name keywords ("may contain X (from the dish name)", still blocking), an English and Indian-language word map; "nuts" = peanut + tree_nut; "fish" recognised | `services/safety.py`, called by the cart and re-checked at preview and place |
| Never break diet (veg, eggetarian, jain, nonveg); a tool argument can only tighten it | `services/safety.py` |
| Closed restaurants take no cart adds or orders | `cart.add_to_cart`, `orders._validate_cart` |
| Delivery only in the user's city, within 12.5 km of its centre (covers every restaurant, max 12.139 km) | `catalog.deliverability` |
| "Under X" means the final total; an honest no-match with the closest totals, never relaxed | `catalog.search_restaurants` |
| Ask again above ₹2,000, the budget or the daily cap (`ASK_USER_AGAIN` until `acknowledge_high_value`) | `cart.spend_check`, `orders.place_order` |
| Confirmation id: server-stored, bound to user, cart hash, unit prices and total; 10 min; single use; idempotent replay | `orders.preview_order`, `orders.place_order` |
| Address only from the profile | `PlaceOrderIn` has no address field |
| Injection shield: instruction-like text removed, `injection_flagged`, audited | `services/injection.py` |
| Honest bill: food + delivery + GST only | `services/billing.py` |
| Scopes on REST and every tool; an assistant token (MCP app, Genie) cannot change the diet, allergies, address, phone or email, erase taste memory, or manage tokens | `api/deps.py`, `mcp_server.py`, `api/routes.py` (`_account_owner`) |
| Genie never places an order without an explicit yes after a bill from an earlier turn | `agent/genie.py` (`_confirm`, `_dispatch`), tested with a rogue model |
| Delivery code: hashed, owner only, hidden from assistants, 5 attempts | `services/delivery.py`, `orders.handover` |

**Key formulas.** ETA = prep minutes + haversine km × 1.4 / 20 km/h × 60, shown as a range (×0.85 to ×1.15);
`max_eta` filters on the top of the range, sorting by speed uses the low end. Delivery fee = ₹10 + ₹3 per road km,
clamped to ₹15..49. GST = 5 % of food + 18 % of the delivery fee. Total = food + delivery fee + GST, nothing else.

## Order simulator and delivery

Status is computed on every read from `placed_at`: no background job, nothing can get stuck. `ORDER_SIM_SPEED`
scales the clock for testing.

| Stage (detail field) | Public status | Starts at (simulated minutes) |
|---|---|---|
| PLACED | PLACED | 0 |
| ACCEPTED | ACCEPTED | 1 |
| PREPARING, RIDER_ASSIGNED, AT_RESTAURANT | PREPARING | 2; 2 + prep × 0.5; out − 2 |
| PICKED_UP, ARRIVING, AT_DOOR | OUT_FOR_DELIVERY | out = 2 + prep; out + travel × 0.8; out + travel |
| DELIVERED | DELIVERED | at handover (delivery code), on arrival if contactless, or 3 min after arrival |

Riders are fictional (24 invented names, initials avatars), chosen by a hash of the order id. Routes were fetched
once from OSRM and stored (`backend/data/routes.json`); at runtime the stored route or a straight line is used, never
a live call. Cancel is allowed before OUT_FOR_DELIVERY, with a full refund. Live updates use SSE
(`/api/orders/{id}/stream`, `/api/genie/conversations/{id}/updates`, one generator in `api/streams.py`), read with
`fetch()` streaming because EventSource cannot send the Authorization header.

## Payments and webhooks

Razorpay **test mode** only; pay on delivery is the default, and MCP and eval orders never need a payment.

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontFamily':'Inter, -apple-system, Segoe UI, Helvetica, Arial, sans-serif','fontSize':'15px','background':'#FBF6EC','primaryColor':'#FFF4EE','primaryTextColor':'#2B2118','primaryBorderColor':'#C4420E','secondaryColor':'#F3EADB','tertiaryColor':'#FBF6EC','lineColor':'#8A7A69','textColor':'#2B2118','clusterBkg':'#FBF6EC','clusterBorder':'#E8DDCB','titleColor':'#2B2118','edgeLabelBackground':'#FBF6EC','actorBkg':'#FFF4EE','actorBorder':'#C4420E','actorTextColor':'#2B2118','actorLineColor':'#8A7A69','signalColor':'#6A5A49','signalTextColor':'#2B2118','labelBoxBkgColor':'#F3EADB','labelBoxBorderColor':'#C4420E','labelTextColor':'#2B2118','loopTextColor':'#2B2118','noteBkgColor':'#F3EADB','noteBorderColor':'#E8DDCB','noteTextColor':'#2B2118','activationBkgColor':'#F3EADB','sequenceNumberColor':'#FFFFFF','transitionColor':'#8A7A69','transitionLabelColor':'#2B2118','stateLabelColor':'#2B2118','relationColor':'#8A7A69','relationLabelBackground':'#FBF6EC','relationLabelColor':'#2B2118','attributeBackgroundColorOdd':'#FFFFFF','attributeBackgroundColorEven':'#FBF6EC','xyChart':{'backgroundColor':'#FBF6EC','titleColor':'#2B2118','xAxisLabelColor':'#6A5A49','yAxisLabelColor':'#6A5A49','xAxisTitleColor':'#6A5A49','yAxisTitleColor':'#6A5A49','xAxisLineColor':'#E8DDCB','yAxisLineColor':'#E8DDCB','xAxisTickColor':'#E8DDCB','yAxisTickColor':'#E8DDCB','plotColorPalette':'#C4420E'}}}}%%
sequenceDiagram
    participant W as Web app
    participant B as Backend
    participant RZ as Razorpay (test mode)
    rect rgb(251, 246, 236)
    W->>B: POST /api/payments/order {confirmation_id}
    B->>B: every place_order check first (id, cart, limits)
    B->>RZ: order for exactly the confirmation's final total, receipt = confirmation id
    RZ-->>W: checkout (test card, test bank)
    W->>B: POST /api/payments/verify {payment id, signature}
    B->>B: HMAC-SHA256 signature with the key secret
    B->>B: place the order, mark the payment paid
    RZ-->>B: webhook (HMAC over the raw body)
    B->>B: event id already seen? ignore : reconcile
    end
```

One confirmation can be paid once (`payments.confirmation_id` unique). States: `payment_pending`, `paid`, `failed`,
`refunded`; a cancel before pickup refunds to the source. Tests use a fake Razorpay (`tests/test_payments.py`).

## Deployment

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontFamily':'Inter, -apple-system, Segoe UI, Helvetica, Arial, sans-serif','fontSize':'15px','background':'#FBF6EC','primaryColor':'#FFF4EE','primaryTextColor':'#2B2118','primaryBorderColor':'#C4420E','secondaryColor':'#F3EADB','tertiaryColor':'#FBF6EC','lineColor':'#8A7A69','textColor':'#2B2118','clusterBkg':'#FBF6EC','clusterBorder':'#E8DDCB','titleColor':'#2B2118','edgeLabelBackground':'#FBF6EC','actorBkg':'#FFF4EE','actorBorder':'#C4420E','actorTextColor':'#2B2118','actorLineColor':'#8A7A69','signalColor':'#6A5A49','signalTextColor':'#2B2118','labelBoxBkgColor':'#F3EADB','labelBoxBorderColor':'#C4420E','labelTextColor':'#2B2118','loopTextColor':'#2B2118','noteBkgColor':'#F3EADB','noteBorderColor':'#E8DDCB','noteTextColor':'#2B2118','activationBkgColor':'#F3EADB','sequenceNumberColor':'#FFFFFF','transitionColor':'#8A7A69','transitionLabelColor':'#2B2118','stateLabelColor':'#2B2118','relationColor':'#8A7A69','relationLabelBackground':'#FBF6EC','relationLabelColor':'#2B2118','attributeBackgroundColorOdd':'#FFFFFF','attributeBackgroundColorEven':'#FBF6EC','xyChart':{'backgroundColor':'#FBF6EC','titleColor':'#2B2118','xAxisLabelColor':'#6A5A49','yAxisLabelColor':'#6A5A49','xAxisTitleColor':'#6A5A49','yAxisTitleColor':'#6A5A49','xAxisLineColor':'#E8DDCB','yAxisLineColor':'#E8DDCB','xAxisTickColor':'#E8DDCB','yAxisTickColor':'#E8DDCB','plotColorPalette':'#C4420E'}}}}%%
flowchart LR
    U["Browser"] --> V["Vercel: Next.js"]
    V --> R["Render free web service<br/>Docker: migrate + seed, then uvicorn"]
    C["MCP clients"] --> R
    R --> N[("Neon Postgres")]
    CJ["cron-job.org, every 10 min"] -- "GET /api/ping" --> R
    classDef core fill:#C4420E,stroke:#9A3409,color:#FFFFFF
    classDef muted fill:#F3EADB,stroke:#E8DDCB,color:#2B2118
    class R core
    class CJ muted
```

- **Backend:** the root `Dockerfile` (Python 3.12 slim, non-root user) runs `python -m app.seed` (migrations to
  head, then the idempotent seed) and `uvicorn` behind Render's proxy. `render.yaml` holds the non-secret settings
  (`APP_ENV=production`, the provider order, `LLM_DAILY_BUDGET_USD=0.30`); secrets are set in Render's dashboard.
- **Database:** Neon Postgres, pooled connection with TLS. Local development and tests use SQLite unless
  `USE_POSTGRES=1`, so a dev server can never write to production.
- **Frontend:** Vercel builds `frontend/` only; `NEXT_PUBLIC_API_URL` points at Render, and `FRONTEND_ORIGIN`
  limits CORS on the backend.
- **Keep-alive:** Render's free tier sleeps after idle time, so cron-job.org calls `/api/ping` every 10 minutes.
- Step by step: [docs/DEPLOY.md](docs/DEPLOY.md).

## Observability

- `GET /api/health`: the database, which features are on (never a key value), LLM provider state including rate-limit
  pauses, the day's Claude spend against the budget, and the per-IP limits.
- `GET /api/ping`: a cheap liveness check for the keep-alive.
- **Audit log** (`audit_events`): every tool call and block, by actor; shown to the user as "What the AI did".
- **LLM usage** (`genie_turn_usage`): provider, model, tokens, latency and cost per Genie turn.
- **Logs:** uvicorn access and app logs on Render; no secrets or tokens are logged.
- **Server-Timing** on every response: `db;dur=…;desc="N queries", external;dur=…;desc="N calls", total;dur=…`
  (`backend/app/server_timing.py`), visible in the browser's Network tab, also cross-origin.
- `scripts/live_check.py <url> --mcp` checks a deployment end to end; `scripts/check_env.py` lists configured keys;
  `scripts/perf_check.py <url>` times every API call the web app makes (see Performance).
- Not built: an error-reporting service (Sentry is on the roadmap).

## Performance

Targets: under 1 s for each page API and under 2 s for login, measured against the live backend with
`python scripts/perf_check.py https://twiggy-backend-oylq.onrender.com --compare docs/perf/live-before-2026-12-26.json`.
Render's free plan gives the server a small share of one CPU, so CPU time (not the database) was the bottleneck.

- **The catalogue is in memory** (`services/catalog_cache.py`): the 120 restaurants and 3000 dishes are loaded
  once per database and reused by search, menus, categories, cuisines and safe alternatives. Before, every web search
  loaded its city (20 restaurants, 500 dishes) from Postgres twice. The cache is read only, never used by cart,
  preview or order (they read the database), and is dropped by any ORM write to a restaurant or dish.
- **Listing verdicts are remembered** (`catalog.view_verdict` / `view_safe`): keyed by every input of the safety
  check (profiles, dish name, diet type, Jain flag, allergens), so the answer is always what a fresh check gives.
  The guardrails (cart, preview, place) keep calling the uncached `verdict()`.
- **Login hashing** uses argon2id with OWASP's minimum (19 MiB, 2 passes, 1 lane) instead of the library default
  (64 MiB, 3 passes, 4 lanes): 62 ms of CPU per check instead of 344 ms. Old hashes are upgraded on the next
  successful login; an unknown email does one dummy check, so it takes as long as a wrong password.
- **Nothing waits for an outside service it does not need**: email (Brevo, Resend) and web push are sent after the
  transaction commits on a background thread (`services/background.py`), never for a rolled-back request; weather is
  cached 10 minutes per ~10 km cell (a failure for 1 minute) with a 2.5 s timeout; geocoding is cached with a 3 s
  timeout and an offline fallback; Razorpay calls time out after 8 s (3 s to connect).
- **Database**: one engine per app with a small pool (`pool_size=5`, `pre_ping`, `recycle=300`), the Neon pooled
  endpoint (PgBouncer, so prepared statements are off), Neon in the same region as Render (Singapore).

Local A/B on the same machine and database (old code path re-created in a scratch script, median of 25):

| Endpoint | Before ms (queries) | After ms (queries) |
|---|---|---|
| search, relevance | 112.9 (8) | 40.8 (4) |
| search, rainy_day | 131.0 (8) | 38.5 (4) |
| search "paneer" | 104.0 (7) | 39.2 (3) |
| menu R019 | 34.8 (7) | 24.8 (3) |
| categories | 45.5 (4) | 14.4 (2) |
| password check (CPU) | 344 | 62 |

Not changed on purpose: Genie's time is the language model's (the agent code is frozen for the evals), and the
home page still asks for its 9 shelves at once because it de-duplicates restaurants across them.

## Trade-offs

| Choice | Alternatives considered | Why | Cost |
|---|---|---|---|
| Confirmation id stored in the database | An HMAC-signed, self-contained token | It must be single use, expire, die when the cart changes and replay the same order; all of that needs server state anyway. A unique `orders.confirmation_id` makes double-placing impossible even under parallel calls | One row per preview and a read on place |
| `is_open` gates ordering; `open_hours` is display only | Enforce opening hours by the clock | The dataset defines closed as `is_open: false`, and the hidden tests use it. A clock gate would close different restaurants at different times (12 are open 18:00-02:00), so the same test would pass or fail by time of day | A restaurant can take an order outside its listed hours |
| Routes precomputed once from OSRM | Live routing on each order | No runtime dependency on a public server, and no rate limits; deterministic for tests | Routes run to the city centre; other delivery points get a straight line |
| Provider chain Groq first, then Claude, then OpenRouter | One paid provider | Groq's free tier covers normal traffic at no cost; Claude is the quality fallback within a daily budget; OpenRouter is a reserve | Groq allows 100 requests a day per model; answers can differ between models, so evals run mostly on Claude Haiku 5.5 |
| SQLite in development and tests, Neon Postgres in production | Postgres everywhere | Tests run in seconds with no keys or network; portable column types keep both working; a Neon test branch can run the suite (`USE_POSTGRES=1`) | Rare dialect differences; covered by that optional Postgres run |
| A deterministic mock brain for CI evals | Real-model evals in CI | Free, repeatable, no secrets in CI; asserts 0 constraint violations on every push | It is weaker than a real model (23/25 on held-out: no Hinglish), so real-model runs are separate, paid and labelled |
| No branch grouping: every dataset restaurant stands alone | Group similar names into one chain with branches | Ids and names stay exactly as given (hidden tests use them), and names often do not match the menu, so a shared name says nothing about the food | Similar names appear separately in listings |
| Genie is an MCP client of our own server | Call the services directly | The agent gets exactly the guardrails every external client gets, and the MCP server is exercised on every turn | One extra in-process hop per tool call |
| Order status computed on read | A background job that advances orders | Nothing can get stuck or drift after a restart; deterministic in tests | Status notifications are also computed on read |
| One restaurant per cart | A multi-restaurant basket | One kitchen, one delivery fee, one honest ETA | Two restaurants need two orders |
| Catalogue cached in memory | Query Postgres on every search | Static data; a search was mostly loading it, twice, on a small CPU | Memory for 3000 dishes; a write outside the ORM would need a restart |
| argon2id at OWASP's minimum | The library default | Five times less CPU per login on the free plan, still memory-hard | Cheaper for an attacker with a stolen hash too, within OWASP's guidance |
| Email and push after commit, in the background | Send inside the request | A slow provider never holds up sign-in or an order; nothing is sent for a failed request | A provider error is logged, not shown; the code screen offers "Resend code" |

## Code layout

```
backend/
  app/
    main.py, config.py, db.py, models.py, schemas.py, security.py, seed.py, migrate.py
    mcp_server.py        Twiggy MCP: tools, BearerGate (401), scope check per tool, host check in production
    api/                 deps.py (auth -> Ctx), routes.py (thin REST), genie_routes.py (chat SSE), streams.py (SSE)
    agent/               Genie: genie.py (turn loop), rules.py, prompt.py, llm.py, anthropic_llm.py,
                         mcp_link.py (in-process ASGI or HTTP), mock_brain.py, facts.py, window.py
    services/            the engine (no HTTP, no LLM): safety, injection, catalog, cart, orders, billing,
                         delivery, payments, groups, mood, rain, geo, geocode, addresses, users, email_auth, audit ...
  notifications/         templates (three tones) and delivery rules
  alembic/               migrations 0001 to 0015
  data/                  the dataset (never edited), manifest, routes, landmarks, nutrition, market benchmark
  tests/                 pytest, every key blank
evals/                   run_evals.py, checks.py, cases.py, heldout_cases.py, redteam_cases.py, results/
frontend/                Next.js App Router, TypeScript, Tailwind; scripts/ (browser checks, asset builders)
scripts/                 mcp_smoke.py, live_check.py, check_env.py, dataset_manifest.py, offline data builders
```

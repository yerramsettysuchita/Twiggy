# Deploying Twiggy (Render + Neon backend, Vercel frontend)

The backend (REST API, the MCP server at `/mcp` and Genie) is one Docker web service on Render. Its database is Neon Postgres. The frontend is a Next.js app on Vercel and only needs the backend URL.

Total time is about 40 minutes. You push to GitHub first; Render and Vercel build from the repo. After each step, run the check it names. `scripts/live_check.py` prints PASS or FAIL per check and never prints a token or a key.

## Pre-freeze dry run (26 Dec 2026)

What was checked locally, with nothing sent to Neon, Render, Vercel or Razorpay:
1. **Image:** built from this `Dockerfile`. `.dockerignore` keeps out `.env`, every `backend/*.db` (including the two local backups) and `frontend`, `evals`, `docs`.
2. **Database:** a throwaway Postgres 18 container, migrated to head and seeded (3120 rows), then downgraded to 0012, the revision before rain mode. That also tests 0013's downgrade.
3. **Upgrade on start:** the image was started with `APP_ENV=production`. It upgraded the database to `0013` itself, found 3120 rows unchanged, and printed `feature database: postgresql` and `Uvicorn running`.
4. **Checks against it:**
   - `scripts/live_check.py http://localhost:8300 --mcp`: 10/10;
   - `mcp_smoke`: 17/17 (16 tools listed);
   - mood and rain on Postgres: late night in Bengaluru lists 3 places opening at 10:00; rain mode turns R001 into 56-77 min.
5. **Clean-up:** the containers, network and image were removed afterwards.

**Second dry run (26 Dec, after migration 0015):** a fresh Postgres 18 container, `USE_POSTGRES=1`. Seeded straight to `0015` (3120 rows, `users.remember_taste boolean default true`, `users.taste_reset_at timestamp null`); downgraded to `0014` (both columns gone), upgraded again (back, the sample user kept with memory on); a second seed changed nothing (3120 unchanged). The app on that database: `live_check.py --mcp` 10/10, `mcp_smoke` 17/17. Container removed afterwards.

**Lesson from that run:** a Postgres `DATABASE_URL` is used only with `USE_POSTGRES=1` or `APP_ENV=production`; otherwise the backend falls back to the local SQLite file `backend/twiggy.db` (a safety rule, so a stray Neon URL in a shell never reaches tests). The first attempt forgot `USE_POSTGRES=1` and ran the seed and a 0015 down/up on the local dev file instead: no rows were lost (integrity ok, the 2 local users and their order intact); only the two taste-memory columns went back to their defaults. Render sets `APP_ENV=production` and `scripts/neon_db.py` forces Postgres, so neither can fall back.

**Gaps found and fixed:**
- `NOMINATIM_USER_AGENT` was in this guide but not in `render.yaml`, so the Blueprint never asked for it; it is now `sync: false`.
- `NEXT_PUBLIC_SITE_URL` was missing from the Vercel step; it is now listed.

### By hand, in this order (only you can do these)

| # | Where | What |
|---|---|---|
| 1 | GitHub | Push the commits. |
| 2 | Razorpay dashboard (Test Mode on) | Regenerate the test key pair (the rotation agreed on 24 Dec). Keep the new `rzp_test_` id and secret for step 4; do not paste them anywhere else. |
| 3 | Neon > main branch | Copy the pooled connection string (step 1). Optional: `scripts\neon_db.py check` (skip it if your network cannot reach neon.tech; the Render log in row 5 shows the revision). No manual migration is needed: the container runs `alembic upgrade head` (0015) and the idempotent seed on every start. |
| 4 | Render | Blueprint (step 2), or for an existing service **Environment**. Set every `sync: false` value: `DATABASE_URL`, `JWT_OR_TOKEN_PEPPER` (unchanged forever), `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY`, `FRONTEND_ORIGIN`, `BACKEND_PUBLIC_URL`, `BREVO_API_KEY`, `BREVO_SENDER_EMAIL`, `VAPID_*`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `NOMINATIM_USER_AGENT`. Delete `EMAIL_REAL_ALLOWLIST`, `ALLOW_GUEST_SESSIONS` and `DEMO_ACCOUNT` if present. Then **Manual Deploy**. |
| 5 | Render logs | Look for `Using the Postgres database from DATABASE_URL`, **`database revision: 0015 (head 0015)`**, `rows inserted: ... unchanged: ...`, `feature database: postgresql`, `feature llm: enabled`, `feature payments` saying test mode, and `Uvicorn running`. |
| 6 | Razorpay > Webhooks | URL `$B/api/payments/webhook`, the same secret as `RAZORPAY_WEBHOOK_SECRET`, events `payment.captured`, `payment.failed`, `refund.processed` (step 2b). |
| 7 | Vercel | Root `frontend`, `NEXT_PUBLIC_API_URL=$B`, deploy, then `NEXT_PUBLIC_SITE_URL=$F` and redeploy (step 4). |
| 8 | Render | `FRONTEND_ORIGIN=$F,http://localhost:3000`, save (restarts). |
| 9 | Your terminal | `scripts\live_check.py $B $F --mcp`: every line PASS. |
| 10 | Browser | One test payment (step 7) and a walk through the main screens: home, search, a menu, cart, Genie, tracking. |
| 11 | UptimeRobot | The monitor on `$B/api/health` (step 6). |

## 0. What you need

| Item | Where |
|---|---|
| GitHub repo with this code pushed | your account |
| Neon project, main branch | https://console.neon.tech |
| Render account (free plan is fine) | https://dashboard.render.com |
| Values for the keys in `.env` | your local `.env` (never commit it) |

## 1. Neon: copy the production connection string

1. Neon console > your project > **Branches**. Make sure you are on **main** (production), not your `test` branch.
2. Click **Connect**. Pick **Pooled connection** and the **Python / psycopg** format.
3. Copy the string. It ends with `?sslmode=require&channel_binding=require`. Leave it as it is: `backend/app/config.py` converts it for SQLAlchemy and keeps both settings.

**Check:** from the repo root, run this. It prints only counts and the revision, never the URL.

```
set DATABASE_URL=<paste>
backend\.venv\Scripts\python scripts\neon_db.py check
```

You should see `alembic revision: 0006` (or newer), `restaurants: 120`, `dishes: 3000` and `client TLS: True`. If the branch is empty, run `scripts\neon_db.py upgrade` once; the container also does this on every start. After the first deploy of the 26 Dec code, the same check must say `alembic revision: 0015` (0013 rain mode, 0014 owner audit: rider note, schedule, kitchen requests; 0015 taste memory: `users.remember_taste`, `users.taste_reset_at`).

## 2. Render: create the service from the Blueprint

1. Render dashboard > **New** > **Blueprint**.
2. Connect your GitHub account and pick the repo. Render finds `render.yaml` at the root.
3. Render lists one service, `twiggy-backend` (Docker, free plan, Singapore). It then asks for every variable marked `sync: false`. Fill them in:

| Variable | Value |
|---|---|
| `DATABASE_URL` | the Neon **main** pooled string from step 1 |
| `JWT_OR_TOKEN_PEPPER` | the value from your `.env`. Keep it the same forever, because changing it logs everyone out. Production refuses to start without it. |
| `GROQ_API_KEY` | from `.env` (first LLM provider, free tier) |
| `OPENROUTER_API_KEY` | from your Windows environment (emergency reserve, used after Groq and Claude) |
| `ANTHROPIC_API_KEY` | from `.env` (second provider after Groq, capped by `LLM_DAILY_BUDGET_USD=0.30` a day from `render.yaml`) |
| `FRONTEND_ORIGIN` | for now `http://localhost:3000`. After the Vercel deploy: `https://twiggy-pi.vercel.app,http://localhost:3000` (comma separated) |
| `BACKEND_PUBLIC_URL` | `https://twiggy-backend-oylq.onrender.com` (the live backend; use the URL Render shows if you deploy your own). |
| `BREVO_API_KEY`, `BREVO_SENDER_EMAIL` | from `.env` |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` | from `.env` |
| `NOMINATIM_USER_AGENT` | A name for the app plus a way to reach you, for example `Twiggy/1.0 (https://<your Vercel URL>)`. OpenStreetMap's Nominatim policy requires it. With it set, the address step finds streets and turns the map pin into an address (through our backend, cached, at most 1 request a second). Without it, only city centres and 30 known places are found, and nothing is sent to OpenStreetMap. |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` | from `.env`. Test keys only: the id must start with `rzp_test_` (the server refuses any other). The webhook secret is the one you type in step 2b. |

**Sign-in settings (entry flow, 25 Dec).** Nobody uses the live store without an account, so real verification emails must reach any address:

| On Render > Environment | What to do |
|---|---|
| `EMAIL_REAL_ALLOWLIST` | **Delete it if it is there** (or leave it empty). It is a local safety net that limits real email to the listed addresses. Since 25 Dec the server ignores it when `APP_ENV=production`, but delete it anyway so the settings say what happens. |
| `ALLOW_GUEST_SESSIONS`, `DEMO_ACCOUNT` | **Delete them if they are there.** Guest mode no longer exists anywhere (there is no `/api/auth/guest` route), and `DEMO_ACCOUNT` was renamed. The server ignores both. |
| `SAMPLE_ACCOUNT` | Leave it unset (on). Every start creates or restores the sample account `sample@twiggy.example` / `twiggy-taste-2026`: Sam Taster, verified, vegetarian, peanut allergy, a saved Home address at Cubbon Park, Bengaluru. |
| `EMAIL_SENDS_PER_IP_PER_HOUR` | Do **not** set it. It exists for local check scripts; `0` (no limit) is ignored in production. |

Rate limits and lockouts stay on: 3 emails per address per 15 minutes, 20 per network per hour, and 5 failed sign-ins lock an address for 15 minutes (for the shared sample account, only the network that failed is locked, so one person cannot lock out every judge).

`WEATHER_LIVE=true` comes from the blueprint (`render.yaml`), not from a secret: Open-Meteo is free and needs no key. Live weather only *offers* rain mode ("Live weather says it is raining near you. Turn on rain mode?"); the user turns it on, and only the user's own report lengthens ETAs. With it off, rain mode still works by hand.

These are already set in `render.yaml`, so leave them: `APP_ENV=production`, `TRUSTED_PROXY_HOPS=1`, `AUTO_SEED=false`, `LLM_PROVIDER_ORDER=groq,anthropic,openrouter`, `LLM_MODEL_PRIMARY`, `LLM_MODEL_FALLBACK`, `LLM_DAILY_BUDGET_USD=0.30`, `WEATHER_LIVE=true`, `MCP_ALLOWED_HOSTS`. For an existing service (not a fresh Blueprint), add `WEATHER_LIVE=true` by hand under **Environment**: Render applies a changed blueprint only through **Blueprint sync**.

4. Click **Apply**. The first build takes 3 to 5 minutes. In the **Logs** tab, look for these lines:
   - `database revision: 0015 (head 0015)` (the migration it reached; printed by `app/seed.py`, because Render's free plan has no shell)
   - `rows inserted: ... unchanged: ...` (the seed ran)
   - `feature database: postgresql`
   - `feature llm: enabled: groq > anthropic > openrouter`
   - `Uvicorn running on http://0.0.0.0:8000`

What the container does on start, from the `CMD` line in `Dockerfile`:
1. `python -m app.seed` runs the migrations, then the idempotent seed (it upserts by id, so a restart changes nothing).
2. `uvicorn ... --proxy-headers` starts the app behind Render's proxy.

## 2b. Razorpay webhook (test mode)

The pay sheet confirms a payment by checking its signature on the server. The webhook is a second path, used when the browser closes before that check runs: Razorpay then tells the server directly.

1. Razorpay dashboard. Make sure the **Test Mode** toggle is on (top bar).
2. **Accounts & Settings** > **Webhooks** > **+ Add New Webhook**.
3. Webhook URL: `https://<your-render-url>/api/payments/webhook`.
4. Secret: a long random string you type here. Put the same string in Render as `RAZORPAY_WEBHOOK_SECRET`.
5. Active events: `payment.captured`, `payment.failed`, `refund.processed`. Save.

**Check:** `curl $B/api/payments/config` returns `"enabled": true` and `"mode": "test"`. After your manual test payment (step 7), the webhook's page in Razorpay shows a delivery with response `200`. The server checks each webhook's HMAC signature against the raw body and ignores duplicate event ids.

## 3. Check the deployed service

Replace `$B` with your URL; the live one is `https://twiggy-backend-oylq.onrender.com`.

**One command for all of it:**

```
backend\.venv\Scripts\python scripts\live_check.py $B --mcp
```

It checks health, the dataset counts, security headers (HSTS in production), the eval token contract, one Genie turn over SSE through Render's proxy (answered by Genie's code, so it costs no LLM money) and the 17 MCP smoke steps. Expect every line to say PASS. The table below lists the same checks one by one, for debugging.

| Check | Command | Expected |
|---|---|---|
| Health | `curl $B/api/health` | `restaurants: 120`, `dishes: 3000`, `features.database: postgresql`, an `llm` block with `budget_reached: false` |
| No guest mode | `curl -s -o NUL -w "%{http_code}" -X POST $B/api/auth/guest -H "Content-Type: application/json" -d "{}"` | `404` (or `410`): the path does not exist |
| Store needs a user | `curl -s -o NUL -w "%{http_code}" $B/api/restaurants/R001/menu` | `401` |
| Sample account | `curl -X POST $B/api/auth/login -H "Content-Type: application/json" -d "{\"email\":\"sample@twiggy.example\",\"password\":\"twiggy-taste-2026\"}"` | `{"token": "..."}` |
| Geocoding | `curl $B/api/health` | `features.geocoding` says Nominatim (street-level), not "offline" |
| Eval token | `curl -X POST $B/api/eval/token -H "Content-Type: application/json" -d "{\"diet\":\"veg\",\"allergens\":[\"peanut\"],\"city\":\"Pune\",\"budget\":500}"` | `{"token": "..."}` |
| MCP end to end | `backend\.venv\Scripts\python scripts\mcp_smoke.py $B` | `17/17 steps passed` |
| Genie streaming through the proxy | `curl -N -X POST $B/api/genie/chat -H "Authorization: Bearer <token>" -H "Content-Type: application/json" -d "{\"message\":\"veg biryani\"}"` | `event: meta`, then `event: token` lines arriving one by one, then `event: done` |
| CORS | `curl -s -D - -o NUL -X OPTIONS $B/api/restaurants -H "Origin: http://localhost:3000" -H "Access-Control-Request-Method: GET"` | `access-control-allow-origin: http://localhost:3000` |
| MCP Host check | `curl -s -o NUL -w "%{http_code}" -X POST $B/mcp -H "Host: evil.example" -H "Authorization: Bearer <token>" -H "Content-Type: application/json" -H "Accept: application/json, text/event-stream" -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/list\"}"` | `421` (a normal request to `$B/mcp` returns 200) |

Before you push, the same image was checked locally: `docker build` then `docker run` with `APP_ENV=production` against Postgres 18. Results: health OK, `mcp_smoke` 17/17, Genie SSE OK, CORS OK, Host check 421 and 200.

## 4. Vercel: deploy the frontend

1. https://vercel.com > **Add New** > **Project** > import the same GitHub repo.
2. **Root Directory:** `frontend`. Vercel detects Next.js; keep the default build command (`next build`) and output.
3. **Environment Variables** (Production):

| Variable | Value |
|---|---|
| `NEXT_PUBLIC_API_URL` | `$B`, the Render URL, no trailing slash |
| `NEXT_PUBLIC_SITE_URL` | `$F`, the Vercel URL, no trailing slash. Page metadata (canonical links, share cards) uses it; without it they point at `http://localhost:3000`. Set it after the first deploy shows the URL, then redeploy. |
| `ANDROID_PACKAGE_NAME`, `ANDROID_SHA256_FINGERPRINTS` | leave empty for now; set them after the APK build (from the Android APK build with PWABuilder) |

4. **Deploy.** It takes about 2 minutes. Note the URL; the live one is `https://twiggy-pi.vercel.app`. Call it `$F`.
5. Back in **Render** > `twiggy-backend` > **Environment**, set `FRONTEND_ORIGIN` = `$F,http://localhost:3000`. Save; Render restarts the service.

**Check:**

```
backend\.venv\Scripts\python scripts\live_check.py $B $F
```

This adds the CORS checks (`$F` is allowed, an unknown origin is not) and the page checks (`/`, the manifest, `sw.js`, `offline.html`, `assetlinks.json`). Then, from `frontend`:

```
node scripts\pwa-check.mjs $F
node scripts\genie-live.mjs $F
```

The first should say `all passed` (Chrome's installability verdict, icons, service worker, offline page). The second runs 3 Genie conversations in a real browser. It costs a few LLM calls (about $0.02 at most if Groq is busy).

## 4b. The Postgres test suite on the Neon test branch (once)

The whole pytest suite can run against real Postgres. Use the Neon **test** branch, never main: the suite drops and recreates tables.

1. Neon console > **Branches** > `test` > **Connect** > pooled string.
2. Put it in `.env` as `TEST_DATABASE_URL=...`. Do not use `DATABASE_URL`.
3. From `backend`:

```
set USE_POSTGRES=1
.venv\Scripts\python -m pytest -q
```

**Check:** the same pass count as on SQLite. The header line says the tests ran on postgresql.

## 5. A real MCP client (Claude Desktop, Cursor or MCP Inspector)

- URL: `$B/mcp` (Streamable HTTP)
- Header: `Authorization: Bearer <token from /api/eval/token>`

For MCP Inspector, run `npx @modelcontextprotocol/inspector`, then choose transport **Streamable HTTP**, enter the URL, and add the header under **Authentication**.

## 6. Keep it awake: UptimeRobot (free)

Render's free plan sleeps after 15 minutes without traffic; the first request then takes about a minute. A monitor every 5 minutes keeps it awake. One service running all month is about 744 hours, inside the free 750.

1. https://uptimerobot.com > sign up (free) > **Add New Monitor**.
2. Monitor type **HTTP(s)**. Friendly name `Twiggy backend`. URL `$B/api/health`. Interval **5 minutes**.
3. Optional: under **Advanced**, use a keyword monitor for `"restaurants":120`, so you are alerted if the database is empty, not only if the server is down.
4. Add your email as the alert contact. Save.

**Check:** after 10 minutes the monitor shows **Up** and two green checks. The Render Logs show `GET /api/health 200` every 5 minutes.

The live link must work without you until 31 Jan, so keep the monitor running and keep the Neon project on its free plan; Neon's free plan does not expire. Also watch the LLM credit. Groq's free tier comes first: 100 requests a day, roughly 60 Genie turns (evals measured about 1.6 LLM calls a turn). When that is used up, Genie goes straight to Claude Haiku 5.5, capped at `LLM_DAILY_BUDGET_USD=0.30` a day, about 300 Genie turns (the Haiku evals measured $0.1147 for 124 turns, about $0.0009 a turn). The Anthropic balance is about $5: that covers about 16 days at the full cap, while the worst case until 31 Jan (39 days, every day at the cap) is $11.70. So check `/api/health` (`anthropic_spent_today_usd`) every few days and top up or lower the cap if real traffic is heavy; when the day's cap is reached Genie moves on to OpenRouter, and when that is empty too it says plainly that its AI is paused until midnight IST, while browsing, the cart and ordering keep working. OpenRouter is the emergency reserve: it is used only if Claude also fails or its budget for the day is spent, until its prepaid credit runs out. `/api/health` shows which providers are active, whether the budget is reached, which provider is rate limited and for how long (`rate_limited_for_s`, e.g. Groq after its 100 requests), and the per-IP limits (30 Genie turns a minute).

## 7. One manual test payment (you, about 2 minutes)

Razorpay's test Checkout asks for a phone number. The automated browser test stops there, because it should not type a number that looks real.

1. Open `$F`, add any dish, open the cart, choose **Pay now**. The sheet shows one small "Test mode" label beside the pay button.
2. In Razorpay Checkout, enter your own phone number. Choose **UPI**, enter `success@razorpay` and pay.
3. **Check:** the order page shows "Paid online through Razorpay", and **Invoice** downloads a PDF with the GST breakup. Cancel the order before pickup: it shows "Refunded to source". The Razorpay test dashboard shows the payment and its refund.

## 8. Updating

`autoDeploy` is off on Render, so you decide when production changes. Push to GitHub, then go to Render > `twiggy-backend` > **Manual Deploy** > **Deploy latest commit**. The container migrates and seeds itself on start. Vercel redeploys the frontend on every push to the main branch. Run `live_check.py $B $F` after each deploy.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Deploy fails with `APP_ENV=production needs JWT_OR_TOKEN_PEPPER` | Set `JWT_OR_TOKEN_PEPPER` in Render > Environment. |
| `feature database: sqlite` in the logs | `DATABASE_URL` is missing on Render. |
| MCP returns 421 from a real client | The client's Host is not allowed. Set `BACKEND_PUBLIC_URL` to the exact public URL. A custom domain needs to be in `MCP_ALLOWED_HOSTS`. |
| Browser calls fail with a CORS error | Add the exact frontend origin (scheme, host, no trailing slash) to `FRONTEND_ORIGIN`. |
| Pay now is missing in the cart | `RAZORPAY_KEY_ID` or `RAZORPAY_KEY_SECRET` is missing, or the id does not start with `rzp_test_`. `/api/payments/config` says which. |
| Sign-up says email is not set up | `BREVO_API_KEY` or `BREVO_SENDER_EMAIL` is missing. In production there is no dev mailbox, so the server refuses instead of pretending. |
| The Android app shows an address bar | `ANDROID_PACKAGE_NAME` or `ANDROID_SHA256_FINGERPRINTS` on Vercel does not match the APK (from the Android APK build with PWABuilder). |
| Genie says its AI is paused | Every LLM key is missing, or the Anthropic budget is used up with no other key. `/api/health` > `llm.status` says which. |

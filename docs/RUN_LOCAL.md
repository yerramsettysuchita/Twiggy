# Run Twiggy on your own machine

Written for: the owner (Windows, PowerShell), running the app locally for a manual test.

Use two PowerShell windows: the backend runs in one and the frontend in the other. Each command block sets
its settings only inside that window. Nothing here reads or changes `.env` values you have not set yourself.

## Window 1: backend on port 8100

```powershell
Set-Location <repo>\backend    # the folder you cloned Twiggy into
$env:ORDER_SIM_SPEED = "30"
$env:EMAIL_SENDS_PER_IP_PER_HOUR = "0"
$env:BREVO_API_KEY = " "
$env:RESEND_API_KEY = " "
$env:NOMINATIM_USER_AGENT = " "
$env:EMAIL_REAL_ALLOWLIST = "nobody@invalid.example"
$env:FRONTEND_ORIGIN = "http://localhost:3100"
.venv\Scripts\python ..\scripts\review_server_mock_genie.py 8100
```

What each line does:
- `ORDER_SIM_SPEED = "30"`: orders move through PLACED to DELIVERED 30 times faster, so you can watch tracking in about two minutes.
- `EMAIL_SENDS_PER_IP_PER_HOUR = "0"`: no per-network email limit, so you can sign up several test accounts.
- `BREVO_API_KEY` and `RESEND_API_KEY` set to a single space: no real email is sent, and codes go to the dev outbox instead. In PowerShell 5.1, `= ""` would delete the variable and let `.env` win; a space switches the provider off.
- `NOMINATIM_USER_AGENT = " "`: the offline geocoder (known landmarks only, no internet lookups).
- `EMAIL_REAL_ALLOWLIST`: a safety net, so even a real provider could only send to an address that cannot exist.
- `FRONTEND_ORIGIN`: lets the browser page on 3100 call this backend.
- `review_server_mock_genie.py`: the real app, with Genie on the rule-based mock brain. No LLM key is used and it costs nothing.

On start, the backend:
- uses the **local SQLite file** `backend\twiggy.db`. It never uses Neon here, even if `.env` holds the Neon URL. Neon is used only with `APP_ENV=production` or `USE_POSTGRES=1`.
- creates the database and loads the dataset if the file is empty;
- creates or restores the **sample account** and the **judges' test number**.

It is ready when the window prints `Uvicorn running on http://127.0.0.1:8100`.

### Optional: real email to your own inbox only

Use this when you want the sign-up code to arrive in your real inbox (to see the email itself). Every other address
still goes to the dev outbox, so a typo or a test account never emails a stranger.

1. Check that your `.env` already holds `BREVO_API_KEY` and `BREVO_SENDER_EMAIL` (or `RESEND_API_KEY`). To see
   which keys are set without printing any value, run `.venv\Scripts\python ..\scripts\check_env.py`.
2. In Window 1, leave out the two lines that blank the providers (`$env:BREVO_API_KEY = " "` and
   `$env:RESEND_API_KEY = " "`), so the keys in `.env` are used.
3. Replace the allowlist line with your own address (type it yourself; it is never written into the repo):
   ```powershell
   $env:EMAIL_REAL_ALLOWLIST = "<your email address>"
   ```
   Several addresses: separate them with commas.
4. Start the backend as usual, then sign up on http://localhost:3100/signup with that same address. The 6-digit
   code arrives by email. Any other address you try lands in the dev outbox at http://localhost:3100/dev/mailbox.
5. To go back to the safe mode, close Window 1 and start it again with the original block above.

The allowlist is a local safety net only: with `APP_ENV=production` it is ignored, because every person who signs
up must get their code. Never set it on the hosting service.

### Optional: online maps mode (real address search and live weather)

The default block above runs fully offline. To see the real-location features:

1. In Window 1, leave out the line `$env:NOMINATIM_USER_AGENT = " "`, so the value in `.env` is used.
   - The address form then finds real streets (OpenStreetMap Nominatim, at most 1 request a second, cached).
   - "Use my current location" puts a draggable pin on the map, and the street under the pin is named for you.
2. Add this line to Window 1:
   ```powershell
   $env:WEATHER_LIVE = "true"
   ```
   Live weather (Open-Meteo, no key, cached for 15 minutes per area) then **offers** rain mode when it is raining
   where your address is ("Live weather says it is raining near you. Turn on rain mode?"). You decide: until you
   tap "Turn on", delivery times stay as they were. There is never a rain fee.
3. Start the backend as usual.

Always on, with no setup and no internet calls at runtime:
- **Restaurant areas** (for example "Jogappa Layout, Bengaluru · 8.1 km") come from
  `backend/data/restaurant_localities.json`. It was made once by `scripts/geocode_restaurants.py` and is committed,
  so you never need to rerun it.
- **Road routes** on the tracking map come from `backend/data/routes.json` (precomputed once). A custom pin with no
  stored route shows a smooth line labelled approximate. By the project rule there is no live routing service in
  the app.

To go back to offline mode, start Window 1 again with the original block.

## Window 2: frontend on port 3100

```powershell
Set-Location <repo>\frontend
$env:NEXT_DIST_DIR = ".next-ui"
$env:NEXT_PUBLIC_API_URL = "http://localhost:8100"
$env:NEXT_PUBLIC_SITE_URL = "http://localhost:3100"
npm run build
npx next start -p 3100
```

- `npm run build` takes about 2 to 3 minutes. Run it again only after the code changes; to restart without changes, run just the last line (with `NEXT_DIST_DIR` set in that window).
- `NEXT_PUBLIC_API_URL` is baked in at build time, so the build must run with it set.

It is ready when the window prints `Ready`.

## Check they are up

| What | URL | Expect |
|---|---|---|
| Backend | http://localhost:8100/api/health | `"status":"ok"`, 120 restaurants, 3000 dishes, `"database":"sqlite (fallback: ...)"` |
| Frontend | http://localhost:3100 | the Twiggy first page |
| Dev outbox (email codes and sign-in links) | http://localhost:3100/dev/mailbox | every "sent" email; type an address to filter |

## Accounts to try

- **Sample account:** `sample@twiggy.example` / `twiggy-taste-2026`.
- **Judges' test number:** `+91 90000 00001`, code `246810`. It opens the sample account.
- **Your own sign-up:** the email code arrives in the dev outbox above, not in your inbox. Your phone number is saved as "not verified", because no SMS provider is set up.

## Stop them

Press **Ctrl+C** in each window. To check the ports are free afterwards:

```powershell
netstat -ano | Select-String ':(8100|3100)\s' | Select-String 'LISTENING'
```

No output means both ports are free.

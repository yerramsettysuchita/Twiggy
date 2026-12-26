"""Checks a deployed Twiggy (or a local one) after each deploy step. Prints PASS or FAIL per check, never a token.

Usage:
    backend/.venv/Scripts/python scripts/live_check.py BACKEND_URL [FRONTEND_URL] [--mcp]

    BACKEND_URL   e.g. https://twiggy-backend-oylq.onrender.com
    FRONTEND_URL  e.g. https://twiggy-pi.vercel.app (enables the CORS and page checks)
    --mcp         also runs scripts/mcp_smoke.py against BACKEND_URL (17 steps, places and cancels test orders)

What it checks:
  1. GET /api/health: 200, 120 restaurants, 3000 dishes, and what Genie's LLM is doing (status text only)
  2. security headers on the API (HSTS in production, nosniff, frame denial)
  3. CORS: a preflight from FRONTEND_URL is allowed; one from an unknown origin is not
  4. POST /api/eval/token with the exact contract body returns {"token": ...}
  5. Genie over SSE: one vague turn ("hello") is answered by Genie's code (a clarifying question), so it costs no
     LLM money. Checks the content type, that the first event arrives early (no proxy buffering) and that the
     stream ends with "done".
  6. FRONTEND_URL serves the app, the manifest and the service worker (PWA)
No paid API is called by this script itself.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import httpx

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))
    return ok


def main(api: str, web: str | None, mcp: bool) -> int:
    http = httpx.Client(timeout=90, follow_redirects=True)

    # 1. health (a cold Render free instance can take ~50 s to wake)
    t0 = time.perf_counter()
    r = http.get(f"{api}/api/health")
    body = r.json() if r.status_code == 200 else {}
    check("health 200", r.status_code == 200, f"{time.perf_counter() - t0:.1f} s")
    check("dataset seeded: 120 restaurants, 3000 dishes",
          body.get("restaurants") == 120 and body.get("dishes") == 3000,
          f"{body.get('restaurants')} / {body.get('dishes')}")
    llm = body.get("llm") or {}
    check("Genie LLM status reported", bool(llm.get("status")), llm.get("status", "")[:140])

    # 2. security headers
    h = r.headers
    check("header nosniff", h.get("x-content-type-options", "").lower() == "nosniff")
    check("header frame denial", "deny" in h.get("x-frame-options", "").lower()
          or "frame-ancestors" in h.get("content-security-policy", ""))
    if api.startswith("https://"):
        check("header HSTS", "max-age" in h.get("strict-transport-security", ""))

    # 3. CORS
    if web:
        pre = http.options(f"{api}/api/cart", headers={"Origin": web, "Access-Control-Request-Method": "GET",
                                                        "Access-Control-Request-Headers": "authorization"})
        check("CORS allows the frontend origin", pre.headers.get("access-control-allow-origin") == web,
              f"status {pre.status_code}")
        bad = http.options(f"{api}/api/cart", headers={"Origin": "https://evil.example",
                                                        "Access-Control-Request-Method": "GET"})
        check("CORS refuses an unknown origin", bad.headers.get("access-control-allow-origin") is None)

    # 4. the required eval token contract
    r = http.post(f"{api}/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru",
                                                  "budget": 500})
    token = r.json().get("token") if r.status_code == 200 else None
    check("POST /api/eval/token returns a token", bool(token), f"status {r.status_code}")
    if not token:
        return summary()

    # 5. Genie SSE, a code-only turn
    auth = {"Authorization": f"Bearer {token}", "Accept": "text/event-stream"}
    t0 = time.perf_counter()
    first_at, events = None, []
    with http.stream("POST", f"{api}/api/genie/chat", headers=auth, json={"message": "hello"}) as s:
        ctype = s.headers.get("content-type", "")
        for line in s.iter_lines():
            if line.startswith("event:"):
                first_at = first_at or time.perf_counter() - t0
                events.append(line[6:].strip())
    check("Genie SSE content type", ctype.startswith("text/event-stream"), ctype)
    check("Genie SSE first event early (not buffered)", first_at is not None and first_at < 5,
          f"{first_at:.2f} s" if first_at else "no event")
    check("Genie SSE asks one question and ends with done", "ask" in events and events[-1:] == ["done"],
          ", ".join(dict.fromkeys(events)))

    # 6. frontend and PWA
    if web:
        for path, want in (("/", "text/html"), ("/manifest.webmanifest", "json"), ("/sw.js", "javascript"),
                           ("/offline.html", "text/html"), ("/.well-known/assetlinks.json", "json")):
            r = http.get(web + path)
            check(f"frontend {path}", r.status_code == 200 and want in r.headers.get("content-type", ""),
                  f"{r.status_code} {r.headers.get('content-type', '')}")
            if path == "/":
                check("frontend headers nosniff and no framing",
                      r.headers.get("x-content-type-options") == "nosniff" and r.headers.get("x-frame-options") == "DENY")

    if mcp:
        smoke = Path(__file__).with_name("mcp_smoke.py")
        rc = subprocess.call([sys.executable, str(smoke), api])
        check("MCP smoke (scripts/mcp_smoke.py)", rc == 0, f"exit {rc}")
    return summary()


def summary() -> int:
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed" + (f"; failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(args[0].rstrip("/"), args[1].rstrip("/") if len(args) > 1 else None, "--mcp" in sys.argv))

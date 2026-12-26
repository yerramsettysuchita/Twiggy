"""Time every API call the web app makes on home, login, search and a menu, against a running backend.

    python scripts/perf_check.py https://twiggy-backend-oylq.onrender.com
    python scripts/perf_check.py https://twiggy-backend-oylq.onrender.com --out after.json --compare before.json

Signs in as the public sample account (its email and password are on the login page and in the README), then
calls each endpoint N times (default 3) over one kept-alive connection and prints the median, the fastest run and
the server's own Server-Timing numbers (database time and query count, outside-service time, server total). Last,
it fires the home page's 9 searches at once, the way the browser does, and times the whole burst.

`/api/ping` is the network floor: what any call costs before the server does anything. Never prints the token.
Exit code 1 if a page API's median is over 1000 ms or login is over 2000 ms (the targets in ARCHITECTURE.md, Performance).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import sys
import time

import httpx

SAMPLE = {"email": "sample@twiggy.example", "password": "twiggy-taste-2026"}
MODES = ["relevance", "best_value", "fastest", "protein_forward", "late_night", "calorie_smart", "spice_comfort",
         "rainy_day"]
PAGE_TARGET_MS, LOGIN_TARGET_MS = 1000, 2000


def parse_timing(value: str | None) -> dict:
    if not value:
        return {}
    out = {m.group(1): float(m.group(2)) for m in re.finditer(r"(\w+);dur=([\d.]+)", value)}
    q = re.search(r'desc="(\d+) queries"', value)
    if q:
        out["queries"] = int(q.group(1))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("backend")
    ap.add_argument("-n", type=int, default=3)
    ap.add_argument("--out")
    ap.add_argument("--compare", help="an earlier --out file, to print before and after side by side")
    a = ap.parse_args()
    base = a.backend.rstrip("/")
    client = httpx.Client(timeout=120)

    def timed(method: str, path: str, body: dict | None = None, token: str | None = None, label: str = ""):
        runs, r = [], None
        for _ in range(a.n):
            t0 = time.perf_counter()
            r = client.request(method, base + path, json=body,
                               headers={"Authorization": f"Bearer {token}"} if token else {})
            runs.append((time.perf_counter() - t0) * 1000)
        st = parse_timing(r.headers.get("server-timing"))
        return r, {"endpoint": label or f"{method} {path}", "status": r.status_code,
                   "median_ms": round(statistics.median(runs)), "min_ms": round(min(runs)),
                   "db_ms": st.get("db"), "queries": st.get("queries"), "external_ms": st.get("external"),
                   "server_ms": st.get("total")}

    rows = [timed("GET", "/api/ping")[1], timed("GET", "/api/health")[1]]
    r, row = timed("POST", "/api/auth/login", SAMPLE)
    rows.append(row)
    if r.status_code != 200:
        print(f"login failed with status {r.status_code}; is the sample account on (SAMPLE_ACCOUNT)?")
        return 1
    token = r.json()["token"]
    for path in ["/api/me", "/api/cart", "/api/payments/config", "/api/orders", "/api/notifications?limit=30",
                 "/api/categories", "/api/cuisines", "/api/auth/phone/test"]:
        rows.append(timed("GET", path, token=token)[1])
    for m in MODES:
        rows.append(timed("POST", "/api/restaurants/search", {"mode": m, "limit": 20, "include_closed": False}, token,
                          f"search {m}")[1])
    rows.append(timed("POST", "/api/restaurants/search", {"query": "paneer", "mode": "relevance", "limit": 50}, token,
                      'search "paneer"')[1])
    rows.append(timed("GET", "/api/restaurants/R019/menu", token=token)[1])

    async def burst() -> int:
        async with httpx.AsyncClient(timeout=120) as ac:
            t0 = time.perf_counter()
            await asyncio.gather(*[ac.post(base + "/api/restaurants/search", headers={"Authorization": f"Bearer {token}"},
                                           json={"mode": m, "limit": 20, "include_closed": False})
                                   for m in MODES + ["relevance"]])
            return round((time.perf_counter() - t0) * 1000)

    rows.append({"endpoint": "home: 9 searches at once (wall)", "status": 200,
                 "median_ms": statistics.median([asyncio.run(burst()) for _ in range(a.n)])})

    before = {}
    if a.compare:
        with open(a.compare, encoding="utf-8") as f:
            data = json.load(f)
        before = {x["endpoint"]: x for x in (data["rows"] if isinstance(data, dict) else data)}
    head = "| Endpoint | " + ("Before ms | " if before else "") + "Median ms | Min ms | DB ms | Queries | External ms | Server ms |"
    print(head)
    print("|" + "---|" * (head.count("|") - 1))
    fmt = lambda v: "" if v is None else (f"{v:g}" if isinstance(v, float) else str(v))
    for x in rows:
        old = before.get(x["endpoint"], {}).get("median_ms")
        cells = [x["endpoint"]] + ([fmt(old)] if before else []) + [fmt(x.get(k)) for k in
                 ("median_ms", "min_ms", "db_ms", "queries", "external_ms", "server_ms")]
        print("| " + " | ".join(cells) + " |")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=1)

    slow = [x["endpoint"] for x in rows if x["endpoint"] not in ("home: 9 searches at once (wall)",)
            and x["median_ms"] > (LOGIN_TARGET_MS if "login" in x["endpoint"] else PAGE_TARGET_MS)]
    if slow:
        print("over target: " + ", ".join(slow))
    return 1 if slow else 0


if __name__ == "__main__":
    sys.exit(main())

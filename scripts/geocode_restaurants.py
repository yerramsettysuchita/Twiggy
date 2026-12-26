"""Name the locality of each of the 120 restaurants once, from its dataset coordinates (reverse geocoding, Nominatim).

Offline, one-time, like scripts/geocode_landmarks.py: at most 1 request per second (Nominatim usage policy), our own
NOMINATIM_USER_AGENT, results kept in backend/data/restaurant_localities.json so a rerun calls nothing for restaurants
already named. The app only reads that file (services/localities.py) and never calls Nominatim at runtime.
Nothing in the dataset changes: ids, names, coordinates and prices stay exactly as given; the locality is extra.
Run from the repo root:  backend/.venv/Scripts/python scripts/geocode_restaurants.py
Geocoding data (c) OpenStreetMap contributors, ODbL.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import date
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from check_env import read_dotenv  # noqa: E402

DATASET = ROOT / "backend" / "data" / "twiggy_genie_v1" / "restaurants.json"
OUT = ROOT / "backend" / "data" / "restaurant_localities.json"
REVERSE = "https://nominatim.openstreetmap.org/reverse"
# most specific first: the name people use for the area ("Indiranagar"), not the street
PREFER = ("neighbourhood", "suburb", "quarter", "city_district", "residential", "village", "town")


def locality(address: dict) -> str | None:
    return next((address[k] for k in PREFER if address.get(k)), None)


def main() -> int:
    agent = os.environ.get("NOMINATIM_USER_AGENT") or read_dotenv(ROOT / ".env").get("NOMINATIM_USER_AGENT", "")
    if not agent.strip():
        print("NOMINATIM_USER_AGENT is not set: Nominatim requires an identifying User-Agent.")
        return 2
    restaurants = json.loads(DATASET.read_text(encoding="utf-8"))
    out = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    places = out.setdefault("restaurants", {})
    todo = [r for r in restaurants if r["id"] not in places]
    print(f"{len(restaurants)} restaurants, {len(todo)} to name (about {len(todo) * 1.1:.0f} s)")
    with httpx.Client(headers={"User-Agent": agent.strip()}, timeout=30) as http:
        for i, r in enumerate(todo, 1):
            resp = http.get(REVERSE, params={"lat": r["lat"], "lon": r["lng"], "format": "jsonv2", "zoom": 16,
                                             "addressdetails": 1, "accept-language": "en"})
            resp.raise_for_status()
            addr = resp.json().get("address", {})
            places[r["id"]] = {"locality": locality(addr), "city": r["city"],
                               "osm_city": addr.get("city") or addr.get("state_district") or addr.get("county")}
            if i % 20 == 0 or i == len(todo):
                print(f"  {i}/{len(todo)}  {r['id']}: {places[r['id']]['locality']}")
                OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8")
            time.sleep(1.1)  # Nominatim policy: at most 1 request per second
    out["source"] = "OpenStreetMap Nominatim reverse geocoding of the dataset coordinates (zoom 16)"
    out["attribution"] = "© OpenStreetMap contributors (ODbL)"
    out["fetched"] = out.get("fetched") or date.today().isoformat()
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    named = sum(1 for p in places.values() if p["locality"])
    print(f"named {named}/{len(places)}; wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

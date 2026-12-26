"""Geocode the preset delivery landmarks once (5 well-known public places per city) with Nominatim.

Offline, one-time: at most 1 request per second (Nominatim usage policy), identified by NOMINATIM_USER_AGENT,
results cached in backend/data/geocode_cache.json so a rerun calls nothing for places already found. The app
reads only backend/data/landmarks.json and never calls Nominatim at runtime.

Run from the repo root:  backend/.venv/Scripts/python scripts/geocode_landmarks.py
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
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))
from app.services.geo import CITY_CENTRES, haversine_km  # noqa: E402
from check_env import read_dotenv  # noqa: E402

CACHE = ROOT / "backend" / "data" / "geocode_cache.json"
OUT = ROOT / "backend" / "data" / "landmarks.json"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
MAX_FROM_CENTRE_KM = 12.5  # the service area (DELIVERY_RADIUS_KM, measured from the city centre)

# id, display name, area, Nominatim query. Public places only: parks, monuments, temples, stations, beaches.
LANDMARKS = {
    "Bengaluru": [
        ("BLR-1", "Cubbon Park", "Kasturba Road", "Cubbon Park, Bengaluru"),
        ("BLR-2", "Vidhana Soudha", "Ambedkar Veedhi", "Vidhana Soudha, Bengaluru"),
        ("BLR-3", "Bangalore Palace", "Vasanth Nagar", "Bangalore Palace, Bengaluru"),
        ("BLR-4", "KSR Bengaluru City Railway Station", "Majestic", "KSR Bengaluru City Junction"),
        ("BLR-5", "M. Chinnaswamy Stadium", "MG Road", "M. Chinnaswamy Stadium, Bengaluru"),
    ],
    "Mumbai": [
        ("BOM-1", "Mumbai Airport (CSMIA)", "Vile Parle East", "Chhatrapati Shivaji Maharaj International Airport, Mumbai"),
        ("BOM-2", "Shivaji Park", "Dadar", "Shivaji Park, Dadar, Mumbai"),
        ("BOM-3", "Juhu Beach", "Juhu", "Juhu Beach, Mumbai"),
        ("BOM-4", "Powai Lake", "Powai", "Powai Lake, Mumbai"),
        ("BOM-5", "Bandstand Promenade", "Bandra West", "Bandstand Promenade, Bandra, Mumbai"),
    ],
    "Delhi": [
        ("DEL-1", "India Gate", "Kartavya Path", "India Gate, New Delhi"),
        ("DEL-2", "Connaught Place", "Central Delhi", "Connaught Place, New Delhi"),
        ("DEL-3", "Red Fort", "Chandni Chowk", "Red Fort, Delhi"),
        ("DEL-4", "Humayun's Tomb", "Nizamuddin", "Humayun Tomb, Delhi"),
        ("DEL-5", "Lotus Temple", "Kalkaji", "Lotus Temple, Delhi"),
    ],
    "Hyderabad": [
        ("HYD-1", "Charminar", "Old City", "Charminar, Hyderabad"),
        ("HYD-2", "Birla Mandir", "Naubath Pahad", "Birla Mandir, Hyderabad"),
        ("HYD-3", "Salar Jung Museum", "Darulshifa", "Salar Jung Museum, Hyderabad"),
        ("HYD-4", "Golconda Fort", "Ibrahim Bagh", "Golconda Fort, Hyderabad"),
        ("HYD-5", "Lumbini Park", "Hussain Sagar", "Lumbini Park, Hyderabad"),
    ],
    "Chennai": [
        ("MAA-1", "Marina Beach", "Triplicane", "Marina Beach, Chennai"),
        ("MAA-2", "Chennai Central Railway Station", "Park Town", "Puratchi Thalaivar Dr. M.G. Ramachandran Central Railway Station, Chennai"),
        ("MAA-3", "Kapaleeshwarar Temple", "Mylapore", "Kapaleeshwarar Temple, Mylapore, Chennai"),
        ("MAA-4", "Valluvar Kottam", "Nungambakkam", "Valluvar Kottam, Chennai"),
        ("MAA-5", "Pondy Bazaar", "T. Nagar", "Pondy Bazaar, T. Nagar, Chennai"),
    ],
    "Pune": [
        ("PNQ-1", "Shaniwar Wada", "Shaniwar Peth", "Shaniwar Wada, Pune"),
        ("PNQ-2", "Fergusson College", "Deccan Gymkhana", "Fergusson College, Pune"),
        ("PNQ-3", "Aga Khan Palace", "Kalyani Nagar", "Aga Khan Palace, Pune"),
        ("PNQ-4", "Pune Railway Station", "Agarkar Nagar", "Pune Junction railway station"),
        ("PNQ-5", "Savitribai Phule Pune University", "Ganeshkhind", "Savitribai Phule Pune University"),
    ],
}


def main() -> int:
    agent = (os.environ.get("NOMINATIM_USER_AGENT") or read_dotenv(ROOT / ".env").get("NOMINATIM_USER_AGENT", "")).strip()
    if not agent:
        print("NOMINATIM_USER_AGENT is not set: Nominatim requires an identifying User-Agent.")
        return 2
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    out, problems, calls = {}, [], 0
    with httpx.Client(headers={"User-Agent": agent}, timeout=30) as http:
        for city, places in LANDMARKS.items():
            for lid, name, area, query in places:
                if query not in cache:
                    resp = http.get(NOMINATIM, params={"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "in"})
                    calls += 1
                    resp.raise_for_status()
                    hits = resp.json()
                    cache[query] = ({"lat": float(hits[0]["lat"]), "lng": float(hits[0]["lon"]),
                                     "osm": f"{hits[0].get('osm_type')}/{hits[0].get('osm_id')}",
                                     "display_name": hits[0].get("display_name", "")} if hits else None)
                    CACHE.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")
                    time.sleep(1.1)  # Nominatim policy: at most 1 request per second
                hit = cache[query]
                if not hit:
                    problems.append(f"{lid} {name}: not found")
                    continue
                km = haversine_km(*CITY_CENTRES[city], hit["lat"], hit["lng"])
                if km > MAX_FROM_CENTRE_KM:
                    problems.append(f"{lid} {name}: {km:.1f} km from the {city} centre (outside the service area)")
                    continue
                out.setdefault(city, []).append({
                    "id": lid, "name": name, "area": area, "city": city,
                    "address": f"{name}, {area}, {city}", "lat": round(hit["lat"], 6), "lng": round(hit["lng"], 6),
                    "km_from_centre": round(km, 2), "osm": hit["osm"]})
                print(f"{lid} {name:<36} {km:5.2f} km from centre")
    OUT.write_text(json.dumps({
        "about": "Preset delivery addresses: 5 well-known public places per city, geocoded once by "
                 "scripts/geocode_landmarks.py. Road routes from every restaurant to each are in routes.json.",
        "attribution": "Geocoding (c) OpenStreetMap contributors, ODbL, via Nominatim.",
        "generated_on": date.today().isoformat(), "cities": out}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\n{sum(len(v) for v in out.values())} landmarks stored, {calls} Nominatim calls, problems: {problems or 'none'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

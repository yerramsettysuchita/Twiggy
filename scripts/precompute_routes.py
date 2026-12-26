"""Precompute road routes once, with the public OSRM demo server: restaurant -> city centre, and (Day 4)
restaurant -> each of the 5 preset landmarks of its city (backend/data/landmarks.json).

Why: the tracking map should show the rider following real roads, but the app must never depend
on OSRM at runtime (rate limits, availability). This script runs offline, at most 1 request per
second, and stores simplified polylines in backend/data/routes.json. At runtime the app uses a stored
route when the delivery point is the precomputed one (eval users and default profiles live at the
city centre) and a straight line otherwise.

Route data: OpenStreetMap contributors (ODbL), routed by OSRM (router.project-osrm.org).
Run from the repo root:  backend/.venv/Scripts/python scripts/precompute_routes.py
Resumable: routes already in the file are skipped.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import date
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.geo import CITY_CENTRES  # noqa: E402

RESTAURANTS = ROOT / "backend" / "data" / "twiggy_genie_v1" / "restaurants.json"
OUT = ROOT / "backend" / "data" / "routes.json"
LANDMARKS = ROOT / "backend" / "data" / "landmarks.json"
OSRM = "https://router.project-osrm.org/route/v1/driving/{a_lng},{a_lat};{b_lng},{b_lat}"
MAX_POINTS = 60


def simplify(coords: list[list[float]]) -> list[list[float]]:
    if len(coords) <= MAX_POINTS:
        return coords
    step = (len(coords) - 1) / (MAX_POINTS - 1)
    return [coords[round(i * step)] for i in range(MAX_POINTS)]


def fetch(http, r: dict, end: tuple[float, float], to: str) -> dict:
    url = OSRM.format(a_lng=r["lng"], a_lat=r["lat"], b_lng=end[1], b_lat=end[0])
    resp = http.get(url, params={"overview": "full", "geometries": "geojson"})
    resp.raise_for_status()
    route = resp.json()["routes"][0]
    coords = [[round(lat, 5), round(lng, 5)] for lng, lat in route["geometry"]["coordinates"]]
    # start and end exactly at the restaurant and the delivery point so the runtime match is exact
    coords = simplify([[r["lat"], r["lng"]], *coords, [end[0], end[1]]])
    return {"to": to, "coords": coords, "distance_km": round(route["distance"] / 1000, 2),
            "duration_min": round(route["duration"] / 60, 1)}


def main() -> int:
    restaurants = json.loads(RESTAURANTS.read_text(encoding="utf-8"))
    landmarks = json.loads(LANDMARKS.read_text(encoding="utf-8"))["cities"] if LANDMARKS.exists() else {}
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"routes": {}}
    routes = data["routes"]
    to_landmarks = data.setdefault("landmark_routes", {})
    headers = {"User-Agent": "twiggy-genie-route-precompute/0.1 (offline, one-time)"}
    jobs = [(r, CITY_CENTRES[r["city"]], "city_centre") for r in restaurants if r["id"] not in routes]
    jobs += [(r, (lm["lat"], lm["lng"]), lm["id"]) for r in restaurants for lm in landmarks.get(r["city"], [])
             if lm["id"] not in to_landmarks.get(r["id"], {})]
    failed = []
    print(f"{len(jobs)} routes to fetch (about {len(jobs)} s at 1 request per second)")
    with httpx.Client(headers=headers, timeout=30) as http:
        for n, (r, end, to) in enumerate(jobs, 1):
            try:
                route = fetch(http, r, end, to)
                if to == "city_centre":
                    routes[r["id"]] = route
                else:
                    to_landmarks.setdefault(r["id"], {})[to] = route
                print(f"{n:4} {r['id']} -> {to:<11} {route['distance_km']:6} km  {len(route['coords'])} points")
            except (httpx.HTTPError, KeyError, IndexError, ValueError) as err:
                failed.append(f"{r['id']}->{to}")
                print(f"{n:4} {r['id']} -> {to} failed: {type(err).__name__}")
            if n % 50 == 0:  # save progress, so an interruption loses at most 50 calls
                OUT.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
            time.sleep(1.0)  # OSRM demo server policy: at most 1 request per second
    data.update({
        "about": "Road routes restaurant -> city centre (routes) and restaurant -> each preset landmark of its "
                 "city (landmark_routes), precomputed offline by scripts/precompute_routes.py. Runtime falls "
                 "back to a straight line, labelled approximate, when no stored route matches.",
        "attribution": "Route data (c) OpenStreetMap contributors, ODbL. Routing by OSRM (project-osrm.org).",
        "generated_on": date.today().isoformat(),
        "routes": routes,
    })
    OUT.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"\n{len(routes)} centre routes and {sum(len(v) for v in to_landmarks.values())} landmark routes stored, "
          f"{len(failed)} failed: {failed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

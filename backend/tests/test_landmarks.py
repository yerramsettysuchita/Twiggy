"""Day 4 item 4: preset landmark addresses with precomputed road routes; custom pins get an approximate line."""

from __future__ import annotations

import json

from app.config import DATA_DIR
from app.services import delivery, landmarks
from app.services.geo import CITY_CENTRES, haversine_km

RESTAURANTS = json.loads((DATA_DIR / "twiggy_genie_v1" / "restaurants.json").read_text(encoding="utf-8"))


def test_five_public_landmarks_per_city_inside_the_service_area(client):
    for city in CITY_CENTRES:
        r = client.get("/api/addresses/presets", params={"city": city})  # public: no login needed
        assert r.status_code == 200
        items = r.json()
        assert len(items) == 5, city
        for lm in items:
            assert lm["city"] == city and lm["address"].endswith(city)
            assert haversine_km(*CITY_CENTRES[city], lm["lat"], lm["lng"]) <= 12.5
    ids = [lm["id"] for lm in landmarks.presets()]
    assert len(ids) == 30 == len(set(ids))
    assert client.get("/api/addresses/presets", params={"city": "Atlantis"}).status_code == 422


def test_every_restaurant_has_a_road_route_to_each_landmark_of_its_city():
    routes = json.loads(delivery.ROUTES_FILE.read_text(encoding="utf-8"))
    assert "OpenStreetMap" in routes["attribution"]
    for r in RESTAURANTS:
        per = routes["landmark_routes"].get(r["id"], {})
        for lm in landmarks.presets(r["city"]):
            route = per.get(lm["id"])
            assert route and route["coords"][0] == [r["lat"], r["lng"]], (r["id"], lm["id"])
            assert haversine_km(*route["coords"][-1], lm["lat"], lm["lng"]) < 0.01


def test_choosing_a_landmark_sets_the_exact_point_and_city(client, new_user):
    _, h = new_user(city="Bengaluru")
    lm = landmarks.get("HYD-1")
    p = client.patch("/api/me", headers=h, json={"landmark_id": "hyd-1"}).json()
    assert (p["city"], p["address"], p["lat"], p["lng"]) == ("Hyderabad", lm["address"], lm["lat"], lm["lng"])
    # the client cannot send coordinates with a preset, or an unknown preset
    bad = client.patch("/api/me", headers=h, json={"landmark_id": "HYD-2", "lat": 17.0, "lng": 78.0})
    assert bad.status_code == 422
    assert client.patch("/api/me", headers=h, json={"landmark_id": "XXX-9"}).json()["error"]["code"] == "UNKNOWN_LANDMARK"


def test_a_custom_pin_must_be_inside_the_city_service_area(client, new_user):
    _, h = new_user(city="Pune")
    far = client.patch("/api/me", headers=h, json={"lat": 18.75, "lng": 73.40})  # about 53 km out
    assert far.status_code == 422 and far.json()["error"]["code"] == "OUTSIDE_SERVICE_AREA"
    ok = client.patch("/api/me", headers=h, json={"lat": 18.53, "lng": 73.87, "address": "Near Pune station"})
    assert ok.status_code == 200 and ok.json()["lat"] == 18.53


def test_route_for_a_landmark_is_a_road_route_and_a_custom_pin_is_labelled_approximate():
    r = next(x for x in RESTAURANTS if x["city"] == "Chennai")
    lm = landmarks.presets("Chennai")[0]
    coords, source = delivery.route_for(r["id"], (r["lat"], r["lng"]), (lm["lat"], lm["lng"]))
    assert source == "osrm_precomputed" and len(coords) > 2
    coords, source = delivery.route_for(r["id"], (r["lat"], r["lng"]), (13.05, 80.25))
    assert source == "straight_line" and len(coords) == 25
    assert delivery.ROUTE_LABELS[source].startswith("Approximate")

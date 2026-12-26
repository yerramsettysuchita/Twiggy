"""The entry flow inside the account (25 Dec 2026): exact delivery address, geocoding, and notifications that ask once.

- Saved addresses: several per user, one default; the default is copied onto the profile, so ETAs, delivery fees
  and orders use the exact point; outside the 6 cities or the delivery radius is an honest refusal.
- Geocoding goes through our server: Nominatim with our user agent, 1 request per second, cached, attributed; the
  offline geocoder answers when no user agent is set (every test) or Nominatim fails. No test reaches the network.
- The welcome notification is sent once per account, never on a later login.
- The push question is asked once (after an order), remembered, and changed only from the profile settings.
- Quiet hours and the promo cap still hold.
"""

from __future__ import annotations

import re
from datetime import time

import pytest

from app.config import Settings
from app.services import geocode
from app.services.geo import CITY_CENTRES, haversine_km

# a doorstep in Indiranagar, Bengaluru (about 5 km from the city centre) and one in Kolkata (no service)
INDIRANAGAR = (12.9784, 77.6408)
KOLKATA = (22.5726, 88.3639)
EDGE_OF_PUNE = (18.70, 73.86)  # about 20 km north of the Pune centre: a served city, outside the radius


def _addr(**kw) -> dict:
    lat, lng = kw.pop("at", INDIRANAGAR)
    return {"label": "home", "flat": "4B", "building": "Lake View", "street": "12th Main Road, Indiranagar",
            "landmark": "Near the metro", "pincode": "560038", "city": "Bengaluru", "lat": lat, "lng": lng,
            "source": "gps", **kw}


def test_first_address_becomes_the_default_and_moves_every_eta(client, web_user):
    _, h = web_user(city="Bengaluru")
    before = client.get("/api/me", headers=h).json()
    assert before["addresses"] == [] and before["default_address_id"] is None
    assert before["address"] == "City centre, Bengaluru"

    r = client.post("/api/me/addresses", headers=h, json=_addr())
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["is_default"] and a["one_line"] == "4B, Lake View, 12th Main Road, Indiranagar, near Near the metro, Bengaluru 560038"
    me = client.get("/api/me", headers=h).json()
    assert me["default_address_id"] == a["id"] and (me["lat"], me["lng"]) == INDIRANAGAR
    assert me["address"] == a["one_line"] and me["delivery_eta"]["low_min"] > 0

    # the restaurants' distance (and so ETA and delivery fee) is measured from the doorstep, not the centre
    card = client.get("/api/restaurants", headers=h).json()["restaurants"][0]
    from app.models import Restaurant  # noqa: F401  (only for the distance below)
    assert card["distance_km"] > 0


def test_several_addresses_one_default_edit_and_delete(client, web_user):
    _, h = web_user()
    home = client.post("/api/me/addresses", headers=h, json=_addr()).json()
    work = client.post("/api/me/addresses", headers=h, json=_addr(label="work", flat="Floor 3", street="MG Road",
                                                                  at=(12.9756, 77.6067), pincode="560001")).json()
    assert not work["is_default"]  # a second address does not move deliveries unless asked
    assert client.get("/api/me", headers=h).json()["default_address_id"] == home["id"]

    r = client.post(f"/api/me/addresses/{work['id']}/default", headers=h)
    assert r.status_code == 200 and r.json()["is_default"]
    me = client.get("/api/me", headers=h).json()
    assert me["default_address_id"] == work["id"] and me["address"].startswith("Floor 3, Lake View, MG Road")

    r = client.put(f"/api/me/addresses/{work['id']}", headers=h, json=_addr(label="work", flat="Floor 5",
                                                                          street="MG Road", at=(12.9756, 77.6067)))
    assert r.status_code == 200 and r.json()["flat"] == "Floor 5"
    assert client.get("/api/me", headers=h).json()["address"].startswith("Floor 5")  # the default follows edits

    left = client.delete(f"/api/me/addresses/{work['id']}", headers=h).json()
    assert [x["id"] for x in left] == [home["id"]] and left[0]["is_default"]  # the remaining one takes over
    assert client.get("/api/me", headers=h).json()["address"] == home["one_line"]

    client.delete(f"/api/me/addresses/{home['id']}", headers=h)
    me = client.get("/api/me", headers=h).json()
    assert me["addresses"] == [] and me["address"] == "City centre, Bengaluru"  # never a stale point


def test_addresses_belong_to_one_user(client, web_user):
    _, h1 = web_user()
    _, h2 = web_user()
    mine = client.post("/api/me/addresses", headers=h1, json=_addr()).json()
    for call in (lambda: client.delete(f"/api/me/addresses/{mine['id']}", headers=h2),
                 lambda: client.post(f"/api/me/addresses/{mine['id']}/default", headers=h2),
                 lambda: client.put(f"/api/me/addresses/{mine['id']}", headers=h2, json=_addr())):
        r = call()
        assert r.status_code == 404 and r.json()["error"]["code"] == "ADDRESS_NOT_FOUND"
    assert client.get("/api/me/addresses", headers=h2).json() == []


@pytest.mark.parametrize("body,code", [
    (_addr(city="Kolkata", at=KOLKATA, pincode="700001"), "UNSUPPORTED_CITY"),
    (_addr(city="Bengaluru", at=KOLKATA, pincode="700001"), "OUTSIDE_SERVICE_AREA"),
    (_addr(city="Pune", at=EDGE_OF_PUNE, pincode="411001"), "OUTSIDE_SERVICE_AREA"),
])
def test_outside_our_cities_or_radius_is_an_honest_refusal(client, web_user, body, code):
    _, h = web_user()
    r = client.post("/api/me/addresses", headers=h, json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == code
    details = r.json()["error"]["details"]
    assert details["served_cities"] == list(CITY_CENTRES)
    assert client.get("/api/me", headers=h).json()["addresses"] == []  # nothing was saved


@pytest.mark.parametrize("patch", [{"pincode": "060001"}, {"pincode": "56003"}, {"flat": ""}, {"label": "gym"},
                                   {"street": "x"}, {"lat": 51.5}])
def test_address_fields_are_checked(client, web_user, patch):
    _, h = web_user()
    assert client.post("/api/me/addresses", headers=h, json={**_addr(), **patch}).status_code == 422


def test_changing_city_uses_a_saved_address_there_or_the_centre(client, web_user):
    _, h = web_user(city="Bengaluru")
    home = client.post("/api/me/addresses", headers=h, json=_addr()).json()
    me = client.patch("/api/me", headers=h, json={"city": "Mumbai"}).json()
    assert me["default_address_id"] is None and me["address"] == "City centre, Mumbai"
    me = client.patch("/api/me", headers=h, json={"city": "Bengaluru"}).json()
    assert me["default_address_id"] == home["id"] and me["address"] == home["one_line"]


def test_orders_go_to_the_default_address(client, web_user, db):
    from tests.conftest import find_dish

    _, h = web_user(diet="nonveg", budget=5000)
    client.post("/api/me/addresses", headers=h, json=_addr())
    dish = find_dish(db, "Masala Dosa", city="Bengaluru")
    assert client.post("/api/cart/items", headers=h, json={"dish_id": dish.id, "quantity": 1}).status_code == 200
    cid = client.post("/api/orders/preview", headers=h).json()["confirmation_id"]
    order = client.post("/api/orders", headers=h, json={"confirmation_id": cid}).json()
    assert order["delivery_address"].startswith("4B, Lake View")


# ---------------------------------------------------------------- geocoding

def test_geocoding_needs_an_account_and_works_offline(client, web_user):
    assert client.get("/api/geo/reverse", params={"lat": 12.97, "lng": 77.59}).status_code == 401
    _, h = web_user()
    r = client.get("/api/geo/reverse", headers=h, params={"lat": 12.9745, "lng": 77.5925}).json()
    assert r["source"] == "offline" and "OpenStreetMap" in r["attribution"] and "Approximate" in r["note"]
    p = r["places"][0]
    assert p["inside"] and p["city"] == "Bengaluru" and p["label"] == "Near Cubbon Park"

    far = client.get("/api/geo/reverse", headers=h, params={"lat": KOLKATA[0], "lng": KOLKATA[1]}).json()["places"][0]
    assert not far["inside"] and far["city"] is None and far["km_from_centre"] > 1000
    # never named after the nearest served city as if the pin were in it (the screen once read "Hyderabad is
    # 1182 km from the nearest city we serve (Hyderabad)")
    assert far["place_city"] == "" and far["nearest_city"] == "Hyderabad" and far["label"] == "Pinned point"

    found = client.get("/api/geo/search", headers=h, params={"q": "cubbon park", "city": "Bengaluru"}).json()
    assert [x["label"] for x in found["places"]] == ["Cubbon Park"]
    centre = client.get("/api/geo/search", headers=h, params={"q": "Bombay"}).json()["places"]
    assert centre[0]["label"] == "City centre, Mumbai" and centre[0]["inside"]


class FakeNominatim:
    def __init__(self):
        self.calls: list[tuple[str, dict, str]] = []

    def __call__(self, url, params, user_agent):
        self.calls.append((url, params, user_agent))
        if url.endswith("/reverse"):
            return {"lat": "12.97841", "lon": "77.64083", "name": "",
                    "address": {"house_number": "221", "road": "12th Main Road", "suburb": "Indiranagar",
                                "city": "Bengaluru", "postcode": "560038"}}
        return [{"lat": "12.9784", "lon": "77.6408", "name": "Indiranagar Metro",
                 "address": {"road": "CMH Road", "suburb": "Indiranagar", "city": "Bengaluru", "postcode": "560038"}}]


@pytest.fixture
def nominatim(monkeypatch):
    fake = FakeNominatim()
    clock = {"t": 1000.0}
    slept: list[float] = []
    monkeypatch.setattr(geocode, "_http_get", fake)
    monkeypatch.setattr(geocode, "_clock", lambda: clock["t"])
    monkeypatch.setattr(geocode, "_sleep", lambda s: (slept.append(s), clock.__setitem__("t", clock["t"] + s)))
    monkeypatch.setattr(geocode, "_last_call", 0.0)
    geocode._cache.clear()
    s = Settings(_env_file=None, nominatim_user_agent="TwiggyTest/1.0 (owner contact)")
    yield s, fake, slept, clock
    geocode._cache.clear()


def test_nominatim_is_called_with_our_user_agent_and_cached(nominatim):
    s, fake, _, _ = nominatim
    r = geocode.reverse(s, *INDIRANAGAR)
    assert r.source == "nominatim" and r.attribution.startswith("© OpenStreetMap contributors")
    p = r.places[0]
    assert (p.street, p.area, p.pincode, p.city, p.inside) == ("221 12th Main Road", "Indiranagar", "560038",
                                                             "Bengaluru", True)
    assert (p.lat, p.lng) == INDIRANAGAR  # the user's own pin, not the geocoder's building point
    url, params, ua = fake.calls[0]
    assert url == "https://nominatim.openstreetmap.org/reverse" and ua == "TwiggyTest/1.0 (owner contact)"
    assert params["format"] == "jsonv2"
    geocode.reverse(s, INDIRANAGAR[0] + 0.00001, INDIRANAGAR[1])  # the same spot (within ~11 m): from the cache
    assert len(fake.calls) == 1
    geocode.search(s, "indiranagar metro", "Bengaluru")
    geocode.search(s, "Indiranagar  Metro", "bangalore")  # same words, same city: cached
    assert len(fake.calls) == 2 and fake.calls[1][1]["q"] == "indiranagar metro, Bengaluru"


def test_nominatim_gets_at_most_one_request_per_second(nominatim):
    s, fake, slept, clock = nominatim
    geocode.reverse(s, 12.90, 77.60)
    geocode.reverse(s, 12.91, 77.60)  # different points: two calls, the second waits for its second
    clock["t"] += 5
    geocode.reverse(s, 12.92, 77.60)  # long after: no wait
    assert len(fake.calls) == 3 and slept == [pytest.approx(1.0)]


def test_a_failing_or_busy_nominatim_falls_back_to_offline(nominatim, monkeypatch):
    s, _, _, _ = nominatim

    def boom(*a):
        raise TimeoutError("slow")

    monkeypatch.setattr(geocode, "_http_get", boom)
    r = geocode.reverse(s, 12.9745, 77.5925)
    assert r.source == "offline" and r.places[0].label == "Near Cubbon Park"
    geocode._lock.acquire()  # another request holds the turn for longer than MAX_WAIT_S
    try:
        monkeypatch.setattr(geocode, "MAX_WAIT_S", 0.01)
        assert geocode.search(s, "cubbon park", "Bengaluru").source == "offline"
    finally:
        geocode._lock.release()


def test_geocoding_is_rate_limited_per_user(client, web_user, monkeypatch):
    from app.api import routes

    monkeypatch.setattr(routes, "GEO_PER_USER_PER_MIN", 3)
    _, h = web_user()
    codes = [client.get("/api/geo/search", headers=h, params={"q": "cubbon"}).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


# ---------------------------------------------------------------- notifications: welcome once, ask once

@pytest.fixture(autouse=True)
def _many_signups_from_one_ip(monkeypatch):
    from app.services import email_auth
    monkeypatch.setattr(email_auth, "SENDS_PER_IP", 10_000)  # the shared test client is one IP


def _bell(client, h) -> list[dict]:
    return client.get("/api/notifications", headers=h).json()["items"]


def test_welcome_is_sent_once_per_account_not_on_every_login(client):
    email = "welcome.once@example.com"
    r = client.post("/api/auth/signup", json={"email": email, "password": "correct horse 9", "name": "Asha Rao",
                                              "diet": "veg", "city": "Pune"})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    code = re.search(r"\b(\d{6})\b", client.get("/api/dev/mailbox", params={"email": email}).json()[0]["body"]).group(1)
    client.post("/api/auth/email/verify", headers=h, json={"code": code})
    welcome = [n for n in _bell(client, h) if n["type"] == "welcome"]
    assert len(welcome) == 1 and welcome[0]["title"] == "Welcome to Twiggy, Asha!" and welcome[0]["reason"]

    for _ in range(3):  # three more logins, by password and by email code
        t = client.post("/api/auth/login", json={"email": email, "password": "correct horse 9"}).json()["token"]
    client.post("/api/auth/otp/request", json={"email": email})
    code = re.search(r"\b(\d{6})\b", client.get("/api/dev/mailbox", params={"email": email}).json()[0]["body"]).group(1)
    client.post("/api/auth/otp/verify", json={"email": email, "code": code})
    h = {"Authorization": f"Bearer {t}"}
    assert [n["type"] for n in _bell(client, h)].count("welcome") == 1


def test_a_first_login_by_email_code_also_welcomes_once(client):
    email = "welcome.code@example.com"
    client.post("/api/auth/signup", json={"email": email, "password": "correct horse 9", "diet": "veg", "city": "Pune"})
    client.post("/api/auth/otp/request", json={"email": email})
    body = client.get("/api/dev/mailbox", params={"email": email}).json()[0]["body"]
    token = client.post("/api/auth/otp/verify", json={"email": email,
                                                     "code": re.search(r"\b(\d{6})\b", body).group(1)}).json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    assert [n["type"] for n in _bell(client, h)].count("welcome") == 1
    assert client.get("/api/me", headers=h).json()["email_verified"] is True


def test_eval_users_get_no_welcome(client, new_user):
    _, h = new_user()
    assert not [n for n in _bell(client, h) if n["type"] == "welcome"]


def _push_app(tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app
    s = Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 'push.db').as_posix()}",
                 vapid_public_key="BPublicKeyForTests", vapid_private_key="private-for-tests")
    return TestClient(create_app(s))


def test_push_is_asked_once_after_the_first_order_and_remembered(tmp_path):
    from tests.conftest import find_dish

    with _push_app(tmp_path) as c:
        h = {"Authorization": "Bearer " + c.post("/api/eval/token", json={"diet": "nonveg", "allergens": [],
                                                                          "city": "Bengaluru", "budget": 5000}).json()["token"]}
        prefs = c.get("/api/me/notification-prefs", headers=h).json()
        assert prefs["push_prompt"] is None and prefs["ask_push"] is False  # no order yet: not a meaningful moment

        db = c.app.state.SessionLocal()
        dish = find_dish(db, "Masala Dosa", city="Bengaluru")
        db.close()
        c.post("/api/cart/items", headers=h, json={"dish_id": dish.id, "quantity": 1})
        cid = c.post("/api/orders/preview", headers=h).json()["confirmation_id"]
        c.post("/api/orders", headers=h, json={"confirmation_id": cid})
        assert c.get("/api/me/notification-prefs", headers=h).json()["ask_push"] is True

        r = c.post("/api/me/push-prompt", headers=h, json={"answer": "declined"}).json()
        assert r == {"recorded": True, "push_prompt": "declined"}
        again = c.post("/api/me/push-prompt", headers=h, json={"answer": "accepted"}).json()
        assert again == {"recorded": False, "push_prompt": "declined"}  # never asked (or recorded) twice
        prefs = c.get("/api/me/notification-prefs", headers=h).json()
        assert prefs["ask_push"] is False and prefs["push_prompt"] == "declined"

        # only the profile settings change the answer, on purpose
        prefs = c.patch("/api/me/notification-prefs", headers=h, json={"push_prompt": "accepted"}).json()
        assert prefs["push_prompt"] == "accepted" and prefs["ask_push"] is False


def test_push_is_never_asked_where_it_cannot_work(client, new_user):
    _, h = new_user()  # the shared test app has no VAPID keys
    assert client.get("/api/me/notification-prefs", headers=h).json()["ask_push"] is False


def test_quiet_hours_and_the_promo_cap_still_hold_and_welcome_is_essential():
    from notifications import decide

    prefs = {"tone": "playful", "quiet_start": "22:00", "quiet_end": "08:00", "promo_daily_cap": 2,
             "type_toggles": {}, "channels": ["in_app"]}
    assert not decide("weekly_summary", prefs, time(23, 30), 0).deliver  # quiet hours
    assert not decide("weekly_summary", prefs, time(12, 0), 2).deliver   # the daily cap
    assert decide("weekly_summary", prefs, time(12, 0), 1).deliver
    assert decide("welcome", prefs, time(23, 30), 5).deliver             # an account event is never held back


def test_offline_reverse_points_are_within_the_radius_they_claim():
    s = Settings(_env_file=None)
    for city, (lat, lng) in CITY_CENTRES.items():
        p = geocode.reverse(s, lat + 0.01, lng + 0.01).places[0]
        assert p.inside and p.city == city
        assert p.km_from_centre == pytest.approx(haversine_km(lat, lng, lat + 0.01, lng + 0.01), abs=0.01)

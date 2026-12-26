"""D5 rain mode: honest, longer delivery times when it rains; the bill never changes (no rain fee).

Weather is off in tests (WEATHER_LIVE=false), so only the user's own report turns rain mode on: no network call.
"""
from datetime import timedelta

from app.db import utcnow
from app.models import User
from app.services import billing, geo


def eta_of(client, h, rid="R001"):
    cards = client.get("/api/restaurants", headers=h, params={"q": "", "limit": 50}).json()["restaurants"]
    card = next(c for c in cards if c["id"] == rid)
    return card["eta"]["low_min"], card["eta"]["high_min"]


def test_formula_rain_is_slower_and_honest():
    dry, wet = geo.eta_range(20, 5), geo.eta_range(20, 5, raining=True)
    # 5 km straight = 7 km road: prep 20 + 21 min (20 km/h) or + 30 min (14 km/h), then about plus or minus 15 %
    assert dry == (34, 48) and wet == (42, 58)
    assert wet[0] > dry[0] and wet[1] > dry[1]


def test_rain_mode_lengthens_every_eta_and_never_changes_the_bill(client, new_user, db):
    _, h = new_user(diet="veg", city="Bengaluru")
    assert client.get("/api/me", headers=h).json()["rain"] == {"on": False, "source": None, "until": None, "offer": False}
    dry_card = eta_of(client, h)
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1})
    dry_preview = client.post("/api/orders/preview", headers=h).json()

    r = client.put("/api/me/rain", headers=h, json={"raining": True})
    assert r.status_code == 200 and r.json()["on"] is True and r.json()["source"] == "you" and r.json()["until"]
    wet_card = eta_of(client, h)
    wet_cart = client.get("/api/cart", headers=h).json()
    wet_preview = client.post("/api/orders/preview", headers=h).json()
    assert wet_card[0] > dry_card[0] and wet_card[1] > dry_card[1]
    assert wet_preview["eta"]["high_min"] > dry_preview["eta"]["high_min"]
    assert wet_cart["eta"]["high_min"] == wet_preview["eta"]["high_min"]  # one answer everywhere
    # no rain fee: the same bill to the rupee, and every bill says rain fees are not charged
    assert wet_preview["bill"] == dry_preview["bill"]
    assert "rain fee" in billing.NOT_CHARGED

    # the placed order keeps the rain promise: stored as a rain order, its simulated rider rides at the rain speed
    order = client.post("/api/orders", headers=h, json={"confirmation_id": wet_preview["confirmation_id"]}).json()
    from app.models import Order
    row = db.get(Order, order["order_id"])
    db.refresh(row)
    assert row.rain is True and row.eta_high_min == wet_preview["eta"]["high_min"]
    assert order["eta"]["high_min"] > dry_preview["eta"]["high_min"]  # live countdown uses the slower rider

    assert client.put("/api/me/rain", headers=h, json={"raining": False}).json()["on"] is False
    assert eta_of(client, h) == dry_card


def test_the_report_ends_by_itself(client, new_user, db):
    token, h = new_user(diet="veg", city="Bengaluru")
    client.put("/api/me/rain", headers=h, json={"raining": True})
    me = client.get("/api/me", headers=h).json()
    user = db.get(User, me["id"])
    user.rain_until = utcnow() - timedelta(minutes=1)
    db.commit()
    assert client.get("/api/me", headers=h).json()["rain"]["on"] is False


def test_rain_is_per_user_and_needs_a_token(client, new_user):
    _, a = new_user(diet="veg", city="Bengaluru")
    _, b = new_user(diet="veg", city="Bengaluru")
    client.put("/api/me/rain", headers=a, json={"raining": True})
    assert client.get("/api/me", headers=b).json()["rain"]["on"] is False
    assert client.put("/api/me/rain", json={"raining": True}).status_code == 401


def test_live_weather_only_offers_rain_mode(monkeypatch):
    """Real-location item 5: Open-Meteo says it is raining near the user -> the page offers rain mode; ETAs change
    only after the user says yes (their report). The weather call is faked here: tests never touch the network."""
    from types import SimpleNamespace

    from app.services import rain

    calls = []

    def fake_weather(settings, lat, lng):
        calls.append((lat, lng))
        return {"source": "open-meteo", "raining": True}

    monkeypatch.setattr(rain, "current_weather", fake_weather)
    monkeypatch.setattr(rain, "_weather_cache", {})
    live = SimpleNamespace(weather_live=True)
    user = SimpleNamespace(lat=12.9716, lng=77.5946, rain_until=None)
    s = rain.status(live, user)
    assert s["on"] is False and s["offer"] is True        # offered, not imposed
    assert rain.raining(live, user) is False               # so no ETA changes yet
    rain.status(live, SimpleNamespace(lat=12.9701, lng=77.5911, rain_until=None))
    assert len(calls) == 1                                 # same ~10 km cell within 15 minutes: one call
    rain.report(user, True)                                # the user accepts the offer
    s = rain.status(live, user)
    assert s["on"] is True and s["source"] == "you" and s["offer"] is False
    off = SimpleNamespace(weather_live=False)
    assert rain.status(off, SimpleNamespace(lat=1, lng=1, rain_until=None))["offer"] is False

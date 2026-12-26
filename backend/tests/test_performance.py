"""Performance work (26 Dec): the Server-Timing header, the in-memory catalogue, the remembered listing verdicts,
the weather cache, sends after commit, and the login hash. Each speed-up is checked for staying CORRECT, not only
for being fast: a stale catalogue, a stale verdict or an email sent for a rolled-back code would be a bug."""

from __future__ import annotations

import re
import threading
import time
from types import SimpleNamespace

import httpx

from app.models import Dish, Restaurant, User
from app.security import hash_password, password_needs_rehash, verify_password
from app.services import background, catalog, catalog_cache, mailer, weather
from app.services.safety import DietProfile


def _timing(r) -> dict:
    value = r.headers.get("server-timing", "")
    out = {m.group(1): float(m.group(2)) for m in re.finditer(r"(\w+);dur=([\d.]+)", value)}
    q = re.search(r'db;dur=[\d.]+;desc="(\d+) queries"', value)
    out["queries"] = int(q.group(1)) if q else -1
    return out


def test_every_response_has_server_timing_with_db_external_and_total(client, new_user):
    _, h = new_user(city="Pune")
    r = client.get("/api/restaurants", headers=h, params={"limit": 5})
    assert r.status_code == 200
    t = _timing(r)
    assert {"db", "external", "total"} <= set(t) and t["queries"] >= 1
    assert t["total"] >= t["db"]
    assert "server-timing" in r.headers and "nosniff" in r.headers["x-content-type-options"]
    assert _timing(client.get("/api/health"))["total"] >= 0


def test_server_timing_is_readable_cross_origin(client):
    r = client.get("/api/health", headers={"Origin": "http://localhost:3000"})
    assert "server-timing" in r.headers.get("access-control-expose-headers", "").lower()


def test_search_no_longer_loads_the_city_from_the_database(client, new_user):
    _, h = new_user(city="Mumbai")
    client.get("/api/restaurants", headers=h, params={"limit": 20})  # warm the catalogue
    for mode in ("relevance", "best_value", "fastest", "late_night"):
        t = _timing(client.get("/api/restaurants", headers=h, params={"limit": 20, "mode": mode}))
        assert t["queries"] <= 8, (mode, t)  # token, user, rain, audit rows: no restaurant or dish query
    t = _timing(client.get("/api/restaurants/R021/menu", headers=h))
    assert t["queries"] <= 8, t


def test_catalogue_cache_sees_a_restaurant_closing_and_opening(client, db, new_user):
    _, h = new_user(city="Bengaluru")
    def r001_open() -> bool:
        cards = client.get("/api/restaurants", headers=h, params={"limit": 50, "include_closed": True}).json()
        return next(c["is_open"] for c in cards["restaurants"] if c["id"] == "R001")

    assert r001_open()
    r001 = db.get(Restaurant, "R001")
    try:
        r001.is_open = False
        db.commit()
        assert not r001_open()  # the commit dropped the cached catalogue
    finally:
        r001.is_open = True
        db.commit()
    assert r001_open()


def test_catalogue_cache_sees_a_price_change_on_the_menu(client, db, new_user):
    _, h = new_user(city="Bengaluru")
    price = lambda: next(d["price"] for c in client.get("/api/restaurants/R001/menu", headers=h).json()["categories"]
                         for d in c["dishes"] if d["id"] == "D0001")
    dish = db.get(Dish, "D0001")
    original = dish.price
    assert price() == original
    try:
        dish.price = original + 7
        db.commit()
        assert price() == original + 7
    finally:
        dish.price = original
        db.commit()
    assert price() == original


def test_cached_catalogue_is_complete_and_one_snapshot_per_database(db):
    snap = catalog_cache.snapshot(db)
    assert len(snap.restaurants) == 120 and len(snap.dishes) == 3000
    assert {len(v) for v in snap.by_city.values()} == {20}
    d = snap.dishes["D0001"]
    assert d.restaurant.id == d.restaurant_id  # the back reference works without a session
    assert catalog_cache.snapshot(db) is snap


def test_remembered_listing_verdict_always_equals_the_fresh_guardrail_verdict(db):
    """view_verdict is a memo of verdict(); over every dish and several profiles, they never differ."""
    profiles_list = [
        [DietProfile("veg", frozenset())],
        [DietProfile("jain", frozenset({"dairy"}))],
        [DietProfile("eggetarian", frozenset({"peanut", "tree_nut"}))],
        [DietProfile("nonveg", frozenset({"fish", "shellfish"}))],
        [DietProfile("nonveg", frozenset()), DietProfile("veg", frozenset({"gluten"}), label="Asha")],
    ]
    dishes = list(catalog_cache.snapshot(db).dishes.values())
    for profiles in profiles_list:
        for d in dishes:
            fresh, memo = catalog.verdict(profiles, d), catalog.view_verdict(profiles, d)
            assert (fresh.safe, fresh.reasons, fresh.inferred) == (memo.safe, memo.reasons, memo.inferred), d.id
    v = catalog.view_verdict(profiles_list[1], dishes[0])
    v.reasons.append({"code": "x", "message": "changed by a caller"})
    assert catalog.view_verdict(profiles_list[1], dishes[0]).reasons != v.reasons  # callers get a copy


def test_weather_is_cached_for_ten_minutes_and_a_failure_for_one(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append(timeout)
        return httpx.Response(200, json={"current": {"weather_code": 61, "precipitation": 1.2, "temperature_2m": 24}},
                              request=httpx.Request("GET", url))

    monkeypatch.setattr(weather, "_cache", {})
    monkeypatch.setattr(weather.httpx, "get", fake_get)
    live = SimpleNamespace(weather_live=True, weather_base="https://example.invalid")
    assert weather.current_weather(live, 12.97, 77.59)["raining"] is True
    assert weather.current_weather(live, 12.98, 77.61)["raining"] is True  # same ~10 km cell: no second call
    assert calls == [weather.TIMEOUT_S] and weather.TIMEOUT_S <= 3
    key = (13.0, 77.6)
    monkeypatch.setitem(weather._cache, key, (time.monotonic() - weather.TTL_S - 1, {"raining": False}))
    weather.current_weather(live, 12.97, 77.59)
    assert len(calls) == 2  # expired after ten minutes

    def failing(url, params=None, timeout=None):
        calls.append(timeout)
        raise httpx.ConnectTimeout("slow")

    monkeypatch.setattr(weather.httpx, "get", failing)
    assert weather.current_weather(live, 28.61, 77.21) is None
    assert weather.current_weather(live, 28.61, 77.21) is None
    assert len(calls) == 3  # a failure is remembered too, so a down service costs one wait, not one per search


def test_real_email_is_sent_after_commit_never_for_a_rollback(settings, db, monkeypatch):
    sent, done = [], threading.Event()

    def fake(request: httpx.Request) -> httpx.Response:
        sent.append(request.url.host)
        done.set()
        return httpx.Response(201, json={"messageId": "x"})

    monkeypatch.setattr(mailer, "TRANSPORT", httpx.MockTransport(fake))
    monkeypatch.setattr(settings, "brevo_api_key", "fake-brevo-key")
    monkeypatch.setattr(settings, "brevo_sender_email", "noreply@example.com")

    assert mailer.send_soon(db, settings, "a@example.com", "Hi", "body") == "brevo"
    assert sent == []  # nothing leaves before the commit
    db.rollback()
    time.sleep(0.2)
    assert sent == []  # rolled back: never sent

    mailer.send_soon(db, settings, "a@example.com", "Hi", "body")
    db.commit()
    assert done.wait(5) and sent == ["api.brevo.com"]


def test_dev_mailbox_and_the_production_refusal_stay_immediate(settings, db, monkeypatch):
    assert mailer.send_soon(db, settings, "b@example.com", "Hi", "body") == "dev_mailbox"
    assert db.info.get(background._KEY) in (None, [])  # a database row, nothing queued
    db.rollback()
    monkeypatch.setattr(settings, "app_env", "production")
    import pytest
    with pytest.raises(mailer.EmailUnavailable):
        mailer.send_soon(db, settings, "b@example.com", "Hi", "body")


def test_login_hash_is_owasp_strength_and_old_hashes_are_upgraded_on_login(client, db, web_user):
    from argon2 import PasswordHasher

    h = hash_password("correct horse 9")
    assert h.startswith("$argon2id$v=19$m=19456,t=2,p=1$") and not password_needs_rehash(h)
    email, _ = web_user()
    user = db.scalar(__import__("sqlalchemy").select(User).where(User.email == email))
    old = PasswordHasher().hash("correct horse 9")  # the previous parameters (64 MiB, 3 passes, 4 lanes)
    user.password_hash = old
    db.commit()
    assert password_needs_rehash(old)
    assert client.post("/api/auth/login", json={"email": email, "password": "correct horse 9"}).status_code == 200
    db.expire_all()
    new = db.get(User, user.id).password_hash
    assert new != old and new.startswith("$argon2id$v=19$m=19456,t=2,p=1$") and verify_password(new, "correct horse 9")
    assert client.post("/api/auth/login", json={"email": email, "password": "wrong one"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "nobody.here@example.com", "password": "x"}).status_code == 401

"""Notifications (Addendum 2) as delivered: essentials always, promos by the rules, a reason on every row,
status notifications once per status (computed on read), push only when subscribed, email only when opted in."""

from __future__ import annotations

from datetime import time

from sqlalchemy import select

from app.models import Notification, Order
from app.services import notify as notify_mod

from .test_delivery import _age, _ms
from .test_orders import _order, _user


def _notes(client, h) -> dict:
    return client.get("/api/notifications", headers=h).json()


def test_placing_and_cancelling_notify_with_a_reason(client, new_user):
    h = _user(new_user)
    oid = _order(client, h)["order_id"]
    items = _notes(client, h)["items"]
    placed = next(i for i in items if i["type"] == "order_placed")
    assert oid in placed["body"] and placed["reason"].startswith(f"Your order {oid} was placed.")
    assert "essential" in placed["reason"] and placed["deep_link"] == f"/orders/{oid}"
    client.post(f"/api/orders/{oid}/cancel", headers=h)
    assert any(i["type"] == "order_cancelled" for i in _notes(client, h)["items"])


def test_status_notifications_come_once_per_status_on_read(client, new_user, db):
    h = _user(new_user)
    oid = _order(client, h)["order_id"]
    ms = _ms(db, oid)
    _age(db, oid, ms["PICKED_UP"] + 0.5)
    first = [i["type"] for i in _notes(client, h)["items"]]
    for t in ("order_accepted", "order_preparing", "order_out_for_delivery"):
        assert first.count(t) == 1
    again = [i["type"] for i in _notes(client, h)["items"]]
    assert again.count("order_out_for_delivery") == 1  # reading twice never repeats
    assert db.get(Order, oid).notified_status == "OUT_FOR_DELIVERY"


def test_an_assistant_order_sends_an_ai_receipt(client, app, new_user):
    from .test_delivery import _mcp
    token, h = new_user(budget=5000)
    ok, _ = _mcp(client, app, token, "add_to_cart", {"dish_id": "D0001", "quantity": 1, "replace_cart": True})
    ok, p = _mcp(client, app, token, "preview_order", {})
    ok, o = _mcp(client, app, token, "place_order", {"confirmation_id": p["confirmation_id"]})
    assert ok
    receipt = next(i for i in _notes(client, h)["items"] if i["type"] == "ai_action_receipt")
    assert "place_order" in receipt["body"] and "receipt" in receipt["reason"]


def test_promos_respect_toggle_tone_quiet_hours_and_cap(db, settings, new_user, client, monkeypatch):
    from app.models import User
    _, h = new_user()
    me = client.get("/api/me", headers=h).json()
    user = db.get(User, me["id"])
    monkeypatch.setattr(notify_mod, "datetime", _Fixed(time(13, 0)))  # 1 pm IST, outside quiet hours
    params = {"dish": "Masala Dosa", "restaurant": "Dosa House 41", "price": 220, "city": "Bengaluru", "restaurant_id": "R001"}
    assert notify_mod.notify(db, settings, user, "fair_price_alert", **params)
    assert notify_mod.notify(db, settings, user, "fair_price_alert", **params)
    assert notify_mod.notify(db, settings, user, "fair_price_alert", **params) == []  # daily cap of 2
    db.commit()
    client.patch("/api/me/notification-prefs", headers=h, json={"type_toggles": {"budget_nudge": False}})
    db.expire_all()
    assert notify_mod.notify(db, settings, user, "budget_nudge", spent=1, cap=2) == []  # one-tap unsubscribe
    db.commit()
    monkeypatch.setattr(notify_mod, "datetime", _Fixed(time(23, 0)))  # quiet hours
    client.patch("/api/me/notification-prefs", headers=h, json={"promo_daily_cap": 5})
    db.expire_all()
    assert notify_mod.notify(db, settings, user, "rain_heads_up") == []
    # essentials ignore all of it
    assert notify_mod.notify(db, settings, user, "order_delivered", order_id="TW-X")
    db.commit()


def test_email_only_when_opted_in_and_push_only_when_subscribed(client, new_user, db, settings, monkeypatch):
    from app.services import email_auth
    monkeypatch.setattr(email_auth, "SENDS_PER_IP", 10_000)  # the shared test client already sent many emails
    r = client.post("/api/auth/signup", json={"email": "notify.optin@example.com", "password": "password 123",
                                              "name": "N", "diet": "veg", "allergens": [], "city": "Bengaluru"})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    # a signed-up account orders only after verifying its email (auth-first entry, 25 Dec): the signup code
    import re
    code = re.search(r"\b(\d{6})\b", client.get("/api/dev/mailbox", params={"email": "notify.optin@example.com"}).json()[0]["body"]).group(1)
    assert client.post("/api/auth/email/verify", headers=h, json={"code": code}).status_code == 200
    oid = _order(client, h)["order_id"]
    mails = client.get("/api/dev/mailbox", params={"email": "notify.optin@example.com"}).json()
    assert not any(oid in m["body"] for m in mails)  # default: in-app only
    prefs = client.patch("/api/me/notification-prefs", headers=h, json={"email_essentials": True}).json()
    assert "email" in prefs["channels"]
    oid2 = _order(client, h)["order_id"]
    mails = client.get("/api/dev/mailbox", params={"email": "notify.optin@example.com"}).json()
    assert any(oid2 in m["body"] and "Why you got this" in m["body"] for m in mails)
    # subscribed, but VAPID keys are empty in tests: no push row is stored (it was not sent)
    sub = {"endpoint": "https://push.example.com/abc", "keys": {"p256dh": "k" * 20, "auth": "a" * 10}}
    assert client.post("/api/push/subscribe", headers=h, json=sub).json() == {"subscribed": True}
    oid3 = _order(client, h)["order_id"]
    rows = db.scalars(select(Notification).where(Notification.body.contains(oid3))).all()
    assert {r.channel for r in rows} == {"in_app", "email"}
    assert client.get("/api/push/key").json()["enabled"] is False


class _Fixed:
    """Stand-in for datetime in notify: now() returns today at a fixed IST time."""

    def __init__(self, t):
        self.t = t

    def now(self, tz=None):
        from datetime import datetime
        return datetime.now(tz).replace(hour=self.t.hour, minute=self.t.minute, second=0, microsecond=0)


def _status_rows(db, user_id: int, oid: str) -> list[str]:
    db.expire_all()
    rows = db.scalars(select(Notification).where(Notification.user_id == user_id,
                                                 Notification.channel == "in_app")).all()
    return [r.type for r in rows if oid in r.body and r.type in notify_mod.STATUS_TYPES.values()]


def test_two_pages_reading_at_once_create_one_notification_per_status(client, app, settings, new_user):
    """The race behind duplicate "Kitchen said yes": two requests both load the order while notified_status is
    still PLACED, and both catch up. Interleaved deterministically here: B read the order before A committed."""
    from app.models import User

    h = _user(new_user)
    oid = _order(client, h)["order_id"]
    a, b = app.state.SessionLocal(), app.state.SessionLocal()
    try:
        order_a, order_b = a.get(Order, oid), b.get(Order, oid)  # both pages see notified_status == "PLACED"
        assert order_a.notified_status == order_b.notified_status == "PLACED"
        user_a, user_b = a.get(User, order_a.user_id), b.get(User, order_b.user_id)
        notify_mod.catch_up(a, settings, user_a, order_a, "OUT_FOR_DELIVERY", "10-15 min")
        a.commit()
        notify_mod.catch_up(b, settings, user_b, order_b, "OUT_FOR_DELIVERY", "10-15 min")  # stale view of the order
        b.commit()
        types = _status_rows(a, order_a.user_id, oid)
    finally:
        a.close()
        b.close()
    assert sorted(types) == sorted(["order_accepted", "order_preparing", "order_out_for_delivery"]), types


def test_parallel_polling_requests_never_duplicate(client, new_user, db):
    """Two pages polling GET /api/notifications at the same instant (threads released by a barrier)."""
    import threading

    h = _user(new_user)
    oid = _order(client, h)["order_id"]
    _age(db, oid, _ms(db, oid)["PICKED_UP"] + 0.5)
    gate = threading.Barrier(4)
    codes: list[int] = []

    def poll(path: str) -> None:
        gate.wait()
        codes.append(client.get(path, headers=h).status_code)

    threads = [threading.Thread(target=poll, args=(p,)) for p in
               ("/api/notifications", "/api/notifications", f"/api/orders/{oid}", f"/api/orders/{oid}")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert codes and all(c == 200 for c in codes), codes
    _notes(client, h)  # one more read after the burst
    user_id = client.get("/api/me", headers=h).json()["id"]
    types = _status_rows(db, user_id, oid)
    for t in ("order_accepted", "order_preparing", "order_out_for_delivery"):
        assert types.count(t) == 1, types


def test_dedupe_key_is_unique_per_channel(db, ctx_for):
    ctx = ctx_for()
    first = notify_mod.notify(db, ctx.settings, ctx.user, "order_delivered", dedupe_key="TW-TEST:DELIVERED:x",
                              order_id="TW-TEST")
    again = notify_mod.notify(db, ctx.settings, ctx.user, "order_delivered", dedupe_key="TW-TEST:DELIVERED:x",
                              order_id="TW-TEST")
    db.commit()
    assert len(first) == 1 and again == []
    plain = [notify_mod.notify(db, ctx.settings, ctx.user, "order_delivered", order_id="TW-TEST2") for _ in range(2)]
    assert all(len(p) == 1 for p in plain)  # events without a key (e.g. promos) are not deduplicated

"""Delivery experience (Addendum 9) and live tracking (G3): sub-stages under the unchanged public status,
fictional riders, delivery OTP (hashed, owner only, lockout), contactless, ratings, tip, rider chat,
reorder, routes, SSE streams, order history for "your usual", and the offline market benchmark."""

from __future__ import annotations

import json
import socket
from datetime import timedelta
from pathlib import Path

import pytest

from app.agent.mcp_link import McpLink
from app.db import utcnow
from app.models import Order
from app.services import benchmark, delivery

from .test_genie import parse_sse
from .test_orders import _add, _order, _preview, _user


def _age(db, order_id, minutes):
    o = db.get(Order, order_id)
    o.placed_at = utcnow() - timedelta(minutes=minutes)
    db.commit()
    db.expire_all()
    return o


def _track(client, h, oid):
    r = client.get(f"/api/orders/{oid}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _ms(db, oid) -> dict:
    from app.services.orders import travel_minutes
    o = db.get(Order, oid)
    return delivery.milestones(o.prep_minutes, travel_minutes(o.distance_km), delivery.AUTO_HANDOVER_MIN,
                               bool(o.contactless))


def _mcp(client, app, token, name, args):
    async def go():
        async with McpLink(token, app=app) as link:
            return await link.call(name, args)
    return client.portal.call(go)


# ---------------------------------------------------------------- sub-stages and riders

def test_sub_stages_keep_the_public_status(client, db, new_user):
    h = _user(new_user)
    oid = _order(client, h)["order_id"]
    ms = _ms(db, oid)
    seen = []
    for stage in delivery.STAGE_ORDER[:-1]:  # PLACED .. AT_DOOR by the clock
        _age(db, oid, ms[stage] + 0.05)
        t = _track(client, h, oid)
        assert t["delivery"]["stage"] == stage and t["status"] == delivery.PUBLIC_OF_STAGE[stage]
        assert t["status"] in ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")
        seen.append(t["status"])
    assert seen == sorted(seen, key=["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY"].index)
    _age(db, oid, ms["DELIVERED"] + 0.05)  # unattended simulator: auto handover after arrival
    t = _track(client, h, oid)
    assert t["status"] == "DELIVERED" and t["delivery"]["handover_method"] == "otp_simulated"
    assert t["delivery"]["otp"] is None and t["eta"] is None


def test_rider_is_fictional_deterministic_and_assigned_mid_prep(client, db, new_user):
    h = _user(new_user)
    oid = _order(client, h)["order_id"]
    assert db.get(Order, oid).rider_id == delivery.assign_rider(oid) == delivery.assign_rider(oid)
    ms = _ms(db, oid)
    _age(db, oid, ms["RIDER_ASSIGNED"] - 0.2)
    assert _track(client, h, oid)["delivery"]["rider"] is None
    _age(db, oid, ms["RIDER_ASSIGNED"] + 0.1)
    rider = _track(client, h, oid)["delivery"]["rider"]
    assert rider["fictional"] is True and rider["contact"].startswith("Masked") and len(rider["initials"]) == 2
    assert "photo" not in json.dumps(rider).lower()
    assert len({r[0] for r in delivery.RIDERS}) == len(delivery.RIDERS) >= 20


def test_rider_moves_along_the_stored_route(client, db, new_user):
    h = _user(new_user)
    oid = _order(client, h)["order_id"]
    t = _track(client, h, oid)
    assert t["delivery"]["route_source"] == "osrm_precomputed" and len(t["delivery"]["route"]) > 2
    ms = _ms(db, oid)
    _age(db, oid, (ms["PICKED_UP"] + ms["AT_DOOR"]) / 2)
    t = _track(client, h, oid)
    assert 0.3 < t["rider"]["progress"] < 0.7
    # a delivery point that is not the precomputed one falls back to a smooth curve labelled approximate
    line, src = delivery.route_for("R001", (12.9, 77.5), (13.2, 77.9))
    assert src == "straight_line" and line[0] == [12.9, 77.5] and line[-1] == [13.2, 77.9] and len(line) == 25
    mid = line[12]  # bends to one side of the straight line, never further than the 15 % control offset
    assert mid != [13.05, 77.7] and abs(mid[0] - 13.05) < 0.1 and abs(mid[1] - 77.7) < 0.1
    assert delivery.route_for("R001", (12.9, 77.5), (13.2, 77.9)) == (line, src)  # deterministic


# ---------------------------------------------------------------- delivery OTP

def test_otp_is_hashed_owner_only_and_hands_over(client, db, new_user, app):
    token, h = new_user(budget=5000)
    oid = _order(client, h)["order_id"]
    row = db.get(Order, oid)
    otp = _track(client, h, oid)["delivery"]["otp"]
    assert otp and len(otp) == 4 and otp.isdigit()
    assert otp not in (row.otp_hash or "") and row.otp_hash != otp and len(row.otp_hash) == 64

    # never shown to an MCP client, even with the owner's token
    ok, data = _mcp(client, app, token, "track_order", {"order_id": oid})
    assert ok and data["delivery"]["otp"] is None

    # too early: only while out for delivery
    r = client.post(f"/api/orders/{oid}/handover", headers=h, json={"otp": otp})
    assert r.status_code == 409 and r.json()["error"]["code"] == "HANDOVER_NOT_ALLOWED"

    ms = _ms(db, oid)
    _age(db, oid, ms["AT_DOOR"] + 0.5)
    wrong = f"{(int(otp) + 1) % 10000:04d}"
    r = client.post(f"/api/orders/{oid}/handover", headers=h, json={"otp": wrong})
    assert r.json()["error"]["code"] == "OTP_INVALID" and r.json()["error"]["details"]["attempts_left"] == 4
    r = client.post(f"/api/orders/{oid}/handover", headers=h, json={"otp": otp})
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["status"] == "DELIVERED" and t["delivery"]["handover_method"] == "otp" and t["delivery"]["otp"] is None


def test_otp_locks_after_five_wrong_codes(client, db, new_user):
    h = _user(new_user)
    oid = _order(client, h)["order_id"]
    otp = _track(client, h, oid)["delivery"]["otp"]
    _age(db, oid, _ms(db, oid)["AT_DOOR"] + 0.5)
    wrong = f"{(int(otp) + 5) % 10000:04d}"
    for _ in range(5):
        assert client.post(f"/api/orders/{oid}/handover", headers=h, json={"otp": wrong}).json()["error"]["code"] \
            == "OTP_INVALID"
    r = client.post(f"/api/orders/{oid}/handover", headers=h, json={"otp": otp})
    assert r.json()["error"]["code"] == "OTP_LOCKED"


def test_otp_format_is_validated(client, new_user):
    h = _user(new_user)
    oid = _order(client, h)["order_id"]
    assert client.post(f"/api/orders/{oid}/handover", headers=h, json={"otp": "12a4"}).status_code == 422


def test_contactless_with_instructions(client, db, new_user):
    h = _user(new_user)
    _add(client, h, "D0001", 1, replace=True)
    p = _preview(client, h, contactless=True, delivery_instructions=["leave_at_door", "no_bell"])
    oid = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]}).json()["order_id"]
    t = _track(client, h, oid)
    assert t["delivery"]["contactless"] and t["delivery"]["otp"] is None
    assert t["delivery"]["instructions"] == ["Leave at the door", "Do not ring the bell"]
    ms = _ms(db, oid)
    _age(db, oid, ms["AT_DOOR"] + 0.1)  # contactless: delivered on arrival, no wait at the door
    t = _track(client, h, oid)
    assert t["status"] == "DELIVERED" and t["delivery"]["handover_method"] == "contactless"
    r = client.post(f"/api/orders/{oid}/handover", headers=h, json={"otp": "0000"})
    assert r.json()["error"]["code"] == "HANDOVER_NOT_ALLOWED"


def test_bad_instruction_is_rejected(client, new_user):
    h = _user(new_user)
    _add(client, h, "D0001", 1, replace=True)
    r = client.post("/api/orders/preview", headers=h, json={"delivery_instructions": ["give it to my neighbour"]})
    assert r.status_code == 422


def test_honest_delay_reason(client, db, new_user):
    h = _user(new_user)
    oid = _order(client, h)["order_id"]
    _age(db, oid, 600)
    t = _track(client, h, oid)
    d = t["delivery"]
    assert d["on_time"] in (True, False)
    if not d["on_time"]:
        assert d["delay_reason"] and "OTP" in d["delay_reason"]
    assert delivery.delay_reason(-1, 0, "otp") is None
    assert "kitchen" in delivery.delay_reason(5, 0, "contactless")


# ---------------------------------------------------------------- after delivery

def test_rating_tip_chat_and_reorder(client, db, new_user):
    h = _user(new_user)
    oid = _order(client, h, qty=2)["order_id"]
    r = client.post(f"/api/orders/{oid}/rating", headers=h, json={"food": 5, "rider": 4})
    assert r.json()["error"]["code"] == "NOT_DELIVERED_YET"
    r = client.post(f"/api/orders/{oid}/chat", headers=h, json={"message": "where are you?"})
    assert r.status_code == 200 and r.json()["automated"] is True and "(Automated reply)" in r.json()["reply"]

    _age(db, oid, 600)
    r = client.post(f"/api/orders/{oid}/rating", headers=h, json={"food": 5, "rider": 4, "comment": "hot and fresh"})
    assert r.status_code == 200 and r.json()["delivery"]["rating"] == {"food": 5, "rider": 4, "packaging": None,
                                                                       "comment": "hot and fresh"}
    # owner audit P2.17: packaging is a third, optional rating, and it shows in the order history
    r = client.post(f"/api/orders/{oid}/rating", headers=h, json={"food": 5, "rider": 4, "packaging": 3})
    assert r.json()["delivery"]["rating"]["packaging"] == 3
    assert client.post(f"/api/orders/{oid}/rating", headers=h, json={"food": 5, "rider": 4, "packaging": 0}).status_code == 422
    # the web app's order list (profile, past orders) shows the ratings
    listed = client.get("/api/orders", headers=h).json()
    assert next(o for o in listed if o["order_id"] == oid)["delivery"]["rating"]["packaging"] == 3
    assert client.post(f"/api/orders/{oid}/rating", headers=h, json={"food": 6, "rider": 4}).status_code == 422
    assert client.post(f"/api/orders/{oid}/tip", headers=h, json={"amount": 5}).status_code == 422  # min 10
    r = client.post(f"/api/orders/{oid}/tip", headers=h, json={"amount": 30})
    assert r.status_code == 200 and r.json()["delivery"]["tip_amount"] == 30
    assert r.json()["bill"]["total"] == db.get(Order, oid).total  # a tip is never part of the food bill

    client.delete("/api/cart", headers=h)
    r = client.post(f"/api/orders/{oid}/reorder", headers=h)
    assert r.status_code == 200 and r.json()["added"] == ["D0001"]
    assert r.json()["cart"]["items"][0]["quantity"] == 2


def test_another_user_cannot_touch_my_delivery(client, new_user):
    h = _user(new_user)
    oid = _order(client, h)["order_id"]
    other = _user(new_user)
    for path, body in (("handover", {"otp": "1234"}), ("rating", {"food": 5, "rider": 5}), ("tip", {"amount": 20}),
                       ("chat", {"message": "hi"}), ("reorder", None)):
        r = client.post(f"/api/orders/{oid}/{path}", headers=other, json=body)
        assert r.status_code == 404, path
    assert client.get(f"/api/orders/{oid}/stream?max_seconds=1", headers=other).status_code == 404


# ---------------------------------------------------------------- history ("your usual") over MCP

def test_order_history_excludes_incognito(client, new_user, app):
    token, h = new_user(budget=5000)
    first = _order(client, h)["order_id"]
    _order(client, h, dish="D0002")
    secret = _order(client, h, dish="D0003", incognito=True)["order_id"]
    ok, data = _mcp(client, app, token, "order_history", {"limit": 10})
    ids = [o["order_id"] for o in data["orders"]]
    assert ok and first in ids and secret not in ids and len(ids) == 2
    assert data["orders"][0]["weekday_ist"] and data["usual"]
    assert "D0003" not in {u["dish_id"] for u in data["usual"]}


# ---------------------------------------------------------------- SSE

def test_order_stream_live_then_end(client, db, new_user):
    h = _user(new_user)
    oid = _order(client, h)["order_id"]
    r = client.get(f"/api/orders/{oid}/stream?interval=0.2&max_seconds=1", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    ev = parse_sse(r.text)
    assert ev[0]["event"] == "update" and ev[0]["status"] == "PLACED" and ev[0]["order"]["delivery"]["otp"]
    assert ev[-1]["event"] == "end" and ev[-1]["reason"] == "max_seconds"


def test_order_stream_delivered_ends_immediately(client, db, new_user):
    h = _user(new_user)
    oid = _order(client, h)["order_id"]
    _age(db, oid, 600)
    ev = parse_sse(client.get(f"/api/orders/{oid}/stream?interval=0.2", headers=h).text)
    assert [e["event"] for e in ev] == ["update", "end"]
    assert ev[0]["status"] == "DELIVERED" and "delivered" in ev[0]["message"]


def test_order_stream_sees_changes(client, db, new_user, app):
    """Speed up the simulator so the stream crosses stages within a second."""
    h = _user(new_user)
    oid = _order(client, h)["order_id"]
    old = app.state.settings.order_sim_speed
    app.state.settings.order_sim_speed = 600.0  # 10 simulated minutes per real second
    try:
        ev = parse_sse(client.get(f"/api/orders/{oid}/stream?interval=0.2&max_seconds=8", headers=h).text)
    finally:
        app.state.settings.order_sim_speed = old
    stages = [e["stage"] for e in ev if e["event"] == "update"]
    assert len(stages) >= 3 and stages[-1] == "DELIVERED" and ev[-1]["event"] == "end"
    assert [delivery.STAGE_ORDER.index(s) for s in stages] == sorted(delivery.STAGE_ORDER.index(s) for s in stages)


# ---------------------------------------------------------------- market benchmark (Addendum 5)

def test_benchmark_stub_is_cited_and_labelled():
    data = json.loads(benchmark.BENCHMARK_FILE.read_text(encoding="utf-8"))
    assert data["status"] == "not_collected"
    srcs = " ".join(s["url"] for s in data["manual_fallback"]["sources"])
    for outlet in ("businesstoday.in", "exchange4media.com", "yourstory.com", "inc42.com"):
        assert outlet in srcs
    assert "approximate" in benchmark.market_line() and "Twiggy does not" in benchmark.market_line()
    blob = json.dumps(data).lower()
    assert ".jpg" not in blob and ".png" not in blob  # aggregates only, no images


def test_bill_explanation_has_market_comparison(client, new_user):
    h = _user(new_user)
    _add(client, h, "D0001", 1, replace=True)
    r = client.get("/api/bill/explain", headers=h)
    assert r.status_code == 200 and "approximate" in r.json()["market_comparison"]


def test_benchmark_missing_or_broken_file_still_works(monkeypatch, tmp_path, client, new_user):
    for content in (None, "{not json"):
        f = tmp_path / "mb.json"
        if content is not None:
            f.write_text(content, encoding="utf-8")
        monkeypatch.setattr(benchmark, "BENCHMARK_FILE", f)
        benchmark.load.cache_clear()
        assert benchmark.market_line() is None
        h = _user(new_user)
        _add(client, h, "D0001", 1, replace=True)
        r = client.get("/api/bill/explain", headers=h)
        assert r.status_code == 200 and r.json()["market_comparison"] is None
    benchmark.load.cache_clear()


def test_benchmark_makes_no_network_call_and_anakin_is_offline_only(monkeypatch):
    def no_network(*a, **k):
        raise AssertionError("network call at runtime")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    benchmark.load.cache_clear()
    assert benchmark.market_line("hinglish")
    benchmark.load.cache_clear()
    app_dir = Path(__file__).resolve().parents[1] / "app"
    hits = [p.name for p in app_dir.rglob("*.py") if "anakin" in p.read_text(encoding="utf-8").lower()]
    assert hits == []


@pytest.mark.parametrize("stage", list(delivery.STAGE_LABELS))
def test_every_stage_has_a_label(stage):
    assert delivery.STAGE_LABELS[stage]


def test_a_web_account_sees_the_handover_code_on_their_own_order(client, db, web_user):
    """Day 5 browser test: an account ordering in the web app reached "At your door: share your OTP" with no code
    on screen. A web session is the owner, like an eval token; assistants (genie, MCP) still never see it."""
    _, h = web_user(diet="veg", city="Bengaluru", budget=5000)
    oid = _order(client, h)["order_id"]
    otp = _track(client, h, oid)["delivery"]["otp"]
    assert otp and len(otp) == 4 and otp.isdigit()


# ---------------------------------------------------------------- ETA floor (owner audit P0.5)

@pytest.mark.parametrize("speed", [1.0, 30.0])
def test_live_eta_never_shows_less_than_the_remaining_stages_need(client, db, app, new_user, speed):
    """While the kitchen is cooking, the ETA's low end is at least the rest of the cooking plus the ride, in the
    order's own minutes, also when ORDER_SIM_SPEED runs the clock 30x faster (no "1 to 2 min" while preparing)."""
    h = _user(new_user)
    oid = _order(client, h)["order_id"]
    ms = _ms(db, oid)
    old = app.state.settings.order_sim_speed
    app.state.settings.order_sim_speed = speed
    try:
        for stage in ("PLACED", "PREPARING", "AT_RESTAURANT", "PICKED_UP", "ARRIVING"):
            at = ms[stage] + 0.5  # order minutes after placing
            _age(db, oid, at / speed)  # real minutes ago, at this clock speed
            t = _track(client, h, oid)
            need = ms["AT_DOOR"] - at
            assert t["eta"]["low_min"] >= int(need), (stage, need, t["eta"])
            assert t["eta"]["high_min"] >= t["eta"]["low_min"] + 2
            if stage == "PREPARING":
                assert t["eta"]["low_min"] > 5, t["eta"]  # never "1 to 2 min" while the food is cooking
    finally:
        app.state.settings.order_sim_speed = old

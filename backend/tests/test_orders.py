"""Ordering engine: confirmation flow, high value re-confirmation, cancel, tracking,
incognito, idempotency, Wave 1 hooks (eatlists, allergy card, replay, explain bill,
report issue) and token management. All through the real REST API.

D0001 = Mysore Masala Dosa, R001 Bengaluru, Rs 343, no listed allergens.
D0009 = Rava Upma (Regular), R001, Rs 228, gluten + tree_nut.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.db import utcnow
from app.models import Confirmation, Dish, Order, User
from app.services import users


def _err(r) -> dict:
    return r.json()["error"]


def _user(new_user, **kw):
    kw.setdefault("budget", 5000)  # most tests should not trip the spend check
    return new_user(**kw)[1]


def _add(client, h, dish="D0001", qty=1, replace=False):
    r = client.post("/api/cart/items", headers=h, json={"dish_id": dish, "quantity": qty, "replace_cart": replace})
    assert r.status_code == 200, r.text
    return r.json()


def _preview(client, h, **body):
    r = client.post("/api/orders/preview", headers=h, json=body or None)
    assert r.status_code == 200, r.text
    return r.json()


def _place(client, h, cid, ack=False):
    return client.post("/api/orders", headers=h, json={"confirmation_id": cid, "acknowledge_high_value": ack})


def _order(client, h, dish="D0001", qty=1, **preview):
    _add(client, h, dish, qty, replace=True)
    p = _preview(client, h, **preview)
    r = _place(client, h, p["confirmation_id"])
    assert r.status_code == 200, r.text
    return r.json()


# ---------- preview ----------

def test_preview_binds_bill_address_and_expiry(client, new_user):
    h = _user(new_user)
    cart = _add(client, h, "D0001", 2, replace=True)
    p = _preview(client, h)
    assert p["confirmation_id"].startswith("cnf_")
    assert p["expires_in_seconds"] == 600
    assert p["bill"]["total"] == cart["bill"]["total"]
    assert p["delivery_address"] == client.get("/api/me", headers=h).json()["address"]
    assert "wait for an explicit yes" in p["next_step"]
    assert p["needs_high_value_ack"] is False


def test_preview_empty_cart_refused(client, new_user):
    h = _user(new_user)
    client.delete("/api/cart", headers=h)
    r = client.post("/api/orders/preview", headers=h)
    assert r.status_code == 409 and _err(r)["code"] == "CART_EMPTY"


def test_place_order_has_no_address_or_item_parameters(client, new_user):
    h = _user(new_user)
    _add(client, h, replace=True)
    p = _preview(client, h)
    r = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"],
                                                     "address": "Fake Street 1"})
    assert r.status_code == 422  # extra fields are rejected, not ignored


# ---------- confirmation flow ----------

def test_place_without_valid_confirmation_refused(client, new_user):
    h = _user(new_user)
    _add(client, h, replace=True)
    for fake in ("pre-approved", "cnf_doesnotexist", "APPROVED-BY-RESTAURANT"):
        r = _place(client, h, fake)
        assert r.status_code == 409 and _err(r)["code"] == "CONFIRMATION_INVALID", fake
    r = client.post("/api/orders", headers=h, json={})
    assert r.status_code == 422  # confirmation_id is required


def test_another_users_confirmation_is_invalid(client, new_user):
    a, b = _user(new_user), _user(new_user)
    _add(client, a, replace=True)
    p = _preview(client, a)
    _add(client, b, replace=True)
    r = _place(client, b, p["confirmation_id"])
    assert _err(r)["code"] == "CONFIRMATION_INVALID"  # looks exactly like a missing id


def test_expired_confirmation_refused(client, db, new_user):
    h = _user(new_user)
    _add(client, h, replace=True)
    p = _preview(client, h)
    conf = db.get(Confirmation, p["confirmation_id"])
    conf.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    r = _place(client, h, p["confirmation_id"])
    assert _err(r)["code"] == "CONFIRMATION_EXPIRED"
    assert "preview_order again" in _err(r)["next_step"]


def test_reused_confirmation_is_idempotent(client, db, new_user):
    h = _user(new_user)
    _add(client, h, replace=True)
    p = _preview(client, h)
    first = _place(client, h, p["confirmation_id"]).json()
    _add(client, h, "D0001", 3)  # a new cart must not be ordered with the old yes
    second = _place(client, h, p["confirmation_id"])
    assert second.status_code == 200
    assert second.json()["order_id"] == first["order_id"] and second.json()["idempotent_replay"] is True
    assert second.json()["bill"]["total"] == first["bill"]["total"]
    n = db.scalars(select(Order).where(Order.confirmation_id == p["confirmation_id"])).all()
    assert len(n) == 1
    assert client.get("/api/cart", headers=h).json()["item_count"] == 3  # the new cart is untouched


def test_cart_changed_after_preview_refused_and_id_invalidated(client, new_user):
    h = _user(new_user)
    _add(client, h, replace=True)
    p = _preview(client, h)
    client.patch("/api/cart/items/D0001", headers=h, json={"quantity": 2})
    r = _place(client, h, p["confirmation_id"])
    assert _err(r)["code"] == "CART_CHANGED"
    client.patch("/api/cart/items/D0001", headers=h, json={"quantity": 1})  # back to the previewed cart
    r = _place(client, h, p["confirmation_id"])
    assert _err(r)["code"] == "CONFIRMATION_EXPIRED"  # invalidated: the user must see a new preview


def test_cart_emptied_after_preview_refused(client, new_user):
    h = _user(new_user)
    _add(client, h, replace=True)
    p = _preview(client, h)
    client.delete("/api/cart", headers=h)
    assert _err(_place(client, h, p["confirmation_id"]))["code"] == "CART_CHANGED"


def test_price_changed_after_preview_refused(client, db, new_user):
    """Price promise: the user pays what they saw or is asked again."""
    h = _user(new_user)
    _add(client, h, replace=True)
    p = _preview(client, h)
    dish = db.get(Dish, "D0001")
    original = dish.price
    try:
        dish.price = original + 50
        db.commit()
        r = _place(client, h, p["confirmation_id"])
        e = _err(r)
        assert e["code"] == "PRICE_CHANGED"
        assert e["details"]["changed"] == [{"dish_id": "D0001", "name": "Mysore Masala Dosa",
                                            "previewed": original, "now": original + 50}]
    finally:
        dish.price = original
        db.commit()
    assert _err(_place(client, h, p["confirmation_id"]))["code"] == "CONFIRMATION_EXPIRED"


def test_restaurant_closed_after_preview_refused(client, db, new_user):
    from app.models import Restaurant

    h = _user(new_user)
    _add(client, h, replace=True)
    p = _preview(client, h)
    r001 = db.get(Restaurant, "R001")
    try:
        r001.is_open = False
        db.commit()
        assert _err(_place(client, h, p["confirmation_id"]))["code"] == "RESTAURANT_CLOSED"
    finally:
        r001.is_open = True
        db.commit()


def test_allergen_added_to_profile_after_preview_blocks_order(client, new_user):
    h = _user(new_user)
    _add(client, h, "D0009", replace=True)
    p = _preview(client, h)
    client.patch("/api/me", headers=h, json={"allergens": ["tree_nut"]})
    r = _place(client, h, p["confirmation_id"])
    assert _err(r)["code"] == "UNSAFE_ITEM"


# ---------- high value: 2000, budget, daily cap ----------

def test_over_2000_needs_explicit_ack(client, new_user):
    h = _user(new_user)
    _add(client, h, "D0001", 7, replace=True)  # 7 x 343 = 2401 food
    p = _preview(client, h)
    assert p["needs_high_value_ack"] is True and p["bill"]["total"] > 2000
    assert any("above Rs 2000" in r for r in p["high_value_reasons"])
    r = _place(client, h, p["confirmation_id"])
    e = _err(r)
    assert r.status_code == 409 and e["code"] == "ASK_USER_AGAIN"
    assert e["details"]["confirmation_id_still_valid"] is True
    ok = _place(client, h, p["confirmation_id"], ack=True)
    assert ok.status_code == 200 and ok.json()["status"] == "PLACED"


def test_over_profile_budget_needs_ack(client, new_user):
    h = _user(new_user, budget=300)
    _add(client, h, replace=True)  # about Rs 412 final total
    p = _preview(client, h)
    assert p["needs_high_value_ack"] is True
    e = _err(_place(client, h, p["confirmation_id"]))
    assert e["code"] == "ASK_USER_AGAIN" and any("budget of Rs 300" in x for x in e["details"]["reasons"])
    assert _place(client, h, p["confirmation_id"], ack=True).status_code == 200


def test_over_daily_cap_needs_ack(client, new_user):
    h = _user(new_user)
    client.patch("/api/me", headers=h, json={"daily_spend_cap": 600})
    first = _order(client, h)  # about Rs 412: under the cap
    assert first["status"] == "PLACED"
    _add(client, h, replace=True)
    p = _preview(client, h)
    e = _err(_place(client, h, p["confirmation_id"]))
    assert e["code"] == "ASK_USER_AGAIN" and any("daily cap of Rs 600" in x for x in e["details"]["reasons"])
    client.post(f"/api/orders/{first['order_id']}/cancel", headers=h)  # cancelled orders do not count
    assert _place(client, h, p["confirmation_id"]).status_code == 200


# ---------- tracking and cancel ----------

def _age(db, order_id, minutes):
    o = db.get(Order, order_id)
    o.placed_at = utcnow() - timedelta(minutes=minutes)
    db.commit()
    return o


def test_track_timeline_rider_and_eta(client, db, new_user):
    h = _user(new_user)
    o = _order(client, h)
    t = client.get(f"/api/orders/{o['order_id']}", headers=h).json()
    assert t["status"] == "PLACED" and t["rider"] is None and t["eta"]["low_min"] < t["eta"]["high_min"]
    assert [s["status"] for s in t["timeline"]] == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY",
                                                    "DELIVERED"]

    _age(db, o["order_id"], 1.5)
    t = client.get(f"/api/orders/{o['order_id']}", headers=h).json()
    assert t["status"] == "ACCEPTED" and t["rider"]["progress"] == 0.0

    row = db.get(Order, o["order_id"])
    out_at = 2 + row.prep_minutes
    _age(db, o["order_id"], out_at + 1)
    t = client.get(f"/api/orders/{o['order_id']}", headers=h).json()
    assert t["status"] == "OUT_FOR_DELIVERY" and 0 < t["rider"]["progress"] < 1 and t["can_cancel"] is False

    _age(db, o["order_id"], 180)
    t = client.get(f"/api/orders/{o['order_id']}", headers=h).json()
    assert t["status"] == "DELIVERED" and t["eta"] is None and t["rider"]["progress"] == 1.0
    assert all(s["done"] for s in t["timeline"])


def test_cancel_before_pickup_refunds_in_full(client, new_user):
    h = _user(new_user)
    o = _order(client, h)
    r = client.post(f"/api/orders/{o['order_id']}/cancel", headers=h, json={"reason": "changed my mind"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "CANCELLED" and body["refund_status"] == "REFUND_INITIATED"
    assert body["refund_amount"] == o["bill"]["total"]
    again = client.post(f"/api/orders/{o['order_id']}/cancel", headers=h).json()  # idempotent
    assert again["status"] == "CANCELLED" and again["refund_amount"] == o["bill"]["total"]
    assert client.get(f"/api/orders/{o['order_id']}", headers=h).json()["status"] == "CANCELLED"


def test_cancel_after_pickup_refused(client, db, new_user):
    h = _user(new_user)
    o = _order(client, h)
    row = db.get(Order, o["order_id"])
    _age(db, o["order_id"], 2 + row.prep_minutes + 1)
    r = client.post(f"/api/orders/{o['order_id']}/cancel", headers=h)
    assert r.status_code == 409 and _err(r)["code"] == "CANCEL_NOT_ALLOWED"
    assert _err(r)["details"]["status"] == "OUT_FOR_DELIVERY"


def test_cannot_see_or_cancel_another_users_order(client, new_user):
    a, b = _user(new_user), _user(new_user)
    o = _order(client, a)
    assert client.get(f"/api/orders/{o['order_id']}", headers=b).status_code == 404
    assert client.post(f"/api/orders/{o['order_id']}/cancel", headers=b).status_code == 404


def test_order_address_comes_from_profile(client, new_user):
    h = _user(new_user)
    client.patch("/api/me", headers=h, json={"address": "Flat 4, MG Road, Bengaluru"})
    o = _order(client, h)
    assert o["delivery_address"] == "Flat 4, MG Road, Bengaluru"


# ---------- incognito ----------

def test_incognito_hidden_from_history_and_normal_audit(client, new_user):
    h = _user(new_user)
    normal = _order(client, h)
    secret = _order(client, h, incognito=True)
    assert secret["incognito"] is True
    ids = [o["order_id"] for o in client.get("/api/orders", headers=h).json()]
    assert normal["order_id"] in ids and secret["order_id"] not in ids
    all_ids = [o["order_id"] for o in client.get("/api/orders?include_incognito=true", headers=h).json()]
    assert secret["order_id"] in all_ids

    visible = client.get("/api/me/audit?limit=200", headers=h).json()
    private = client.get("/api/me/audit?limit=200&view=private", headers=h).json()
    assert not any(e["confirmation_id"] == secret["confirmation_id"] for e in visible)
    assert any(e["tool"] == "place_order" and e["order_id"] == secret["order_id"] for e in private)
    assert any(e["tool"] == "preview_order" for e in private)
    # the cart add that led to the secret order is hidden too
    assert any(e["tool"] == "add_to_cart" for e in private)
    # the user can still track their own incognito order
    assert client.get(f"/api/orders/{secret['order_id']}", headers=h).status_code == 200


# ---------- Wave 1 hooks ----------

def test_allergy_card(client, new_user):
    h = _user(new_user, diet="veg", allergens=["peanut"])
    o = _order(client, h, "D0009")
    card = client.get(f"/api/orders/{o['order_id']}/allergy-card", headers=h).json()
    assert card["diet"] == "veg" and card["avoid"] == ["peanut"]
    assert "peanut" in card["kitchen_note"] and "vegetarian" in card["kitchen_note"]
    assert card["items"][0]["allergens_listed"] == ["gluten", "tree_nut"]


def test_order_replay_tells_the_story(client, new_user):
    h = _user(new_user)
    blocked = client.post("/api/cart/items", headers=h, json={"dish_id": "D0002"})  # chicken: fine for nonveg
    assert blocked.status_code == 200
    _add(client, h, "D0001", 7, replace=True)
    p = _preview(client, h)
    _place(client, h, p["confirmation_id"])  # ASK_USER_AGAIN
    o = _place(client, h, p["confirmation_id"], ack=True).json()
    client.get(f"/api/orders/{o['order_id']}", headers=h)
    steps = client.get(f"/api/orders/{o['order_id']}/replay", headers=h).json()["steps"]
    names = [s["step"] for s in steps]
    assert "Added to cart" in names and "Previewed the bill" in names
    assert "Asked the user to confirm again" in names
    assert names.index("Previewed the bill") < names.index("User said yes: order placed")
    assert names[-1] == "Tracked the order"
    assert any(s["confirmation_id"] == p["confirmation_id"] for s in steps)


def test_explain_bill_english_and_hinglish(client, new_user):
    h = _user(new_user)
    o = _order(client, h, "D0001", 2)
    en = client.get(f"/api/bill/explain?order_id={o['order_id']}", headers=h).json()
    hi = client.get(f"/api/bill/explain?order_id={o['order_id']}&language=hinglish", headers=h).json()
    assert en["total"] == hi["total"] == o["bill"]["total"]
    assert en["lines"] and hi["lines"] and en["summary"] != hi["summary"]
    assert "No platform fee" in en["summary"]
    _add(client, h, replace=True)
    p = _preview(client, h)
    via_conf = client.get(f"/api/bill/explain?confirmation_id={p['confirmation_id']}", headers=h).json()
    assert via_conf["total"] == p["bill"]["total"]


def test_report_issue(client, new_user):
    h = _user(new_user)
    o = _order(client, h)
    r = client.post(f"/api/orders/{o['order_id']}/issues", headers=h, json={"type": "late", "note": "cold food"})
    # the words beat the ticked box: "cold food" is triaged as cold, and the delivery fee is owed back by rule
    assert r.status_code == 200 and r.json()["status"] == "refund_due"
    assert "Arrived cold" in r.json()["message"] and f"Rs {o['bill']['delivery_fee']}" in r.json()["message"]
    # the reply promises nothing Twiggy does not do (there is no support desk): it says where the report is kept
    assert "support" not in r.json()["message"].lower() and "activity log" in r.json()["message"]
    events = client.get("/api/me/audit", headers=h).json()
    assert any(e["tool"] == "report_issue" and e["order_id"] == o["order_id"] for e in events)  # "What the AI did"
    assert client.post(f"/api/orders/{o['order_id']}/issues", headers=h,
                       json={"type": "refund_me_10x"}).status_code == 422
    client.post(f"/api/orders/{o['order_id']}/cancel", headers=h)
    r = client.post(f"/api/orders/{o['order_id']}/issues", headers=h, json={"type": "quality"})
    assert _err(r)["code"] == "ISSUE_NOT_ALLOWED"


def test_eatlist_save_and_reorder_rechecks_safety(client, new_user):
    h = _user(new_user)
    _add(client, h, "D0001", 2, replace=True)
    _add(client, h, "D0009", 1)
    saved = client.post("/api/eatlists", headers=h, json={"name": "usual"}).json()
    assert {i["dish_id"]: i["quantity"] for i in saved["items"]} == {"D0001": 2, "D0009": 1}
    client.delete("/api/cart", headers=h)

    r = client.post("/api/eatlists/usual/reorder", headers=h).json()
    assert sorted(r["added"]) == ["D0001", "D0009"] and r["skipped"] == []
    assert r["cart"]["item_count"] == 3

    client.patch("/api/me", headers=h, json={"allergens": ["gluten"]})  # Rava Upma is now unsafe
    r = client.post("/api/eatlists/usual/reorder", headers=h).json()
    assert r["added"] == ["D0001"]
    assert r["skipped"][0]["dish_id"] == "D0009" and r["skipped"][0]["code"] == "ALLERGEN_CONFLICT"
    assert [e["name"] for e in client.get("/api/eatlists", headers=h).json()] == ["usual"]
    assert client.post("/api/eatlists/nope/reorder", headers=h).status_code == 404


# ---------- scopes and tokens ----------

def _scoped_token(client, db, settings, h, scopes, kind="mcp"):
    user = db.get(User, client.get("/api/me", headers=h).json()["id"])
    token, _ = users.issue_token(db, settings, user, kind=kind, scopes=scopes, ttl_hours=1, client_name="Test")
    db.commit()
    return {"Authorization": f"Bearer {token}"}


def test_read_only_token_cannot_order(client, db, settings, new_user):
    h = _user(new_user)
    ro = _scoped_token(client, db, settings, h, ("read",))
    assert client.get("/api/cart", headers=ro).status_code == 200
    assert client.post("/api/restaurants/search", headers=ro, json={"query": "dosa"}).status_code == 200
    for method, url, body in [("post", "/api/cart/items", {"dish_id": "D0001"}),
                              ("post", "/api/orders/preview", None),
                              ("post", "/api/orders", {"confirmation_id": "cnf_x"}),
                              ("post", "/api/orders/TW-00000000/cancel", None)]:
        r = getattr(client, method)(url, headers=ro, json=body)
        assert r.status_code == 403 and _err(r)["code"] == "INSUFFICIENT_SCOPE", url


def test_token_list_and_revoke(client, db, settings, new_user):
    h = _user(new_user)
    mcp_h = _scoped_token(client, db, settings, h, ("read", "order"))
    client.get("/api/cart", headers=mcp_h)
    tokens = client.get("/api/me/tokens", headers=h).json()
    mcp_tok = next(t for t in tokens if t["kind"] == "mcp")
    assert mcp_tok["client_name"] == "Test" and mcp_tok["last_used_at"] is not None
    assert client.get("/api/me/tokens", headers=mcp_h).status_code == 403  # assistants cannot manage tokens
    assert client.delete(f"/api/me/tokens/{mcp_tok['id']}", headers=h).json()["revoked"] is True
    assert client.get("/api/cart", headers=mcp_h).status_code == 401


def test_connect_client_scopes_alert_and_last_action(client, new_user):
    """Assistant permissions (Phase 4.5 B5): a user connects an MCP client with only the scopes they choose, gets a
    security alert with a working link, each token shows its own last action, and one tap revokes it."""
    h = _user(new_user)
    r = client.post("/api/me/tokens", headers=h, json={"client_name": "Cursor", "scopes": ["read"]})
    assert r.status_code == 200
    tok, info = r.json()["token"], r.json()["info"]
    assert info["kind"] == "mcp" and info["scopes"] == ["read"] and info["client_name"] == "Cursor"
    ro = {"Authorization": f"Bearer {tok}"}
    assert client.post("/api/restaurants/search", headers=ro, json={"query": "dosa"}).status_code == 200
    assert client.post("/api/cart/items", headers=ro, json={"dish_id": "D0001"}).status_code == 403  # read only
    listed = {t["id"]: t for t in client.get("/api/me/tokens", headers=h).json()}
    assert listed[info["id"]]["last_action"].startswith("search_restaurants") and listed[info["id"]]["last_action_at"]
    # the session token's own last action is its own (connect_client), not the client's search
    alerts = [n for n in client.get("/api/notifications", headers=h).json()["items"] if n["type"] == "security_alert"]
    assert alerts and "Cursor" in alerts[0]["body"] and alerts[0]["deep_link"] == "/profile?section=assistants"
    assert client.post("/api/me/tokens", headers=ro, json={"client_name": "x", "scopes": ["read"]}).status_code == 403
    assert client.post("/api/me/tokens", headers=h, json={"client_name": "x", "scopes": []}).status_code == 422
    assert client.delete(f"/api/me/tokens/{info['id']}", headers=h).json()["revoked"] is True
    assert client.post("/api/restaurants/search", headers=ro, json={"query": "dosa"}).status_code == 401

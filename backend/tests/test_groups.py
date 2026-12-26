"""Group order room (Phase 4.5 Batch C): every rule in services/groups.py, over REST."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.db import utcnow
from app.models import Dish, GroupRoom
from app.services import groups


def _room(client, h, rid="R001", **kw):
    r = client.post("/api/groups", headers=h, json={"restaurant_id": rid, **kw})
    assert r.status_code == 200, r.text
    return r.json()["code"]


def _join(client, code, name, diet="nonveg", allergens=()):
    r = client.post(f"/api/groups/{code}/join", json={"name": name, "diet": diet, "allergens": list(allergens)})
    assert r.status_code == 200, r.text
    return {"X-Group-Key": r.json()["member_key"]}


def _dish(db, rid, **where):
    for d in db.query(Dish).filter(Dish.restaurant_id == rid).order_by(Dish.id):
        if all(fn(d) for fn in where.values()):
            return d
    raise AssertionError(f"no dish in {rid} for {list(where)}")


@pytest.fixture
def host(web_user):
    return web_user(diet="nonveg", budget=5000)[1]


def test_code_is_unguessable_and_room_lives_two_hours(client, db, host):
    code = _room(client, host)
    assert len(code) >= 12
    room = db.get(GroupRoom, code)
    assert timedelta(hours=1, minutes=59) < room.expires_at - room.created_at <= timedelta(hours=2)
    assert client.get("/api/groups/nonexistent-code-x/preview").status_code == 404


def test_state_needs_the_host_login_or_a_member_key(client, host):
    code = _room(client, host)
    assert client.get(f"/api/groups/{code}").status_code == 401  # nothing sent: 401 before the room is looked up
    assert client.get(f"/api/groups/{code}", headers={"X-Group-Key": "made-up"}).status_code == 403
    m = _join(client, code, "Ravi")
    assert client.get(f"/api/groups/{code}", headers=m).json()["me"]["name"] == "Ravi"
    assert client.get(f"/api/groups/{code}", headers=host).json()["me"]["is_host"] is True
    pub = client.get(f"/api/groups/{code}/preview").json()
    assert pub["people"] == 2 and "allergens" not in str(pub)


def test_menu_and_adds_are_safe_for_everyone(client, db, host):
    code = _room(client, host)
    veg = _join(client, code, "Asha", diet="veg", allergens=["peanut"])
    menu = client.get(f"/api/groups/{code}/menu", headers=veg).json()
    assert menu["dishes"] and menu["hidden_unsafe"] > 0
    nonveg = _dish(db, "R001", nv=lambda d: d.veg_type == "nonveg")
    r = client.post(f"/api/groups/{code}/items", headers=host, json={"dish_id": nonveg.id})
    assert r.status_code == 409 and r.json()["error"]["code"] == "NOT_SAFE_FOR_GROUP" and "Asha" in r.json()["error"]["message"]
    ok = menu["dishes"][0]["dish_id"]
    st = client.post(f"/api/groups/{code}/items", headers=veg, json={"dish_id": ok}).json()
    assert st["items"][0]["member"] == "Asha" and st["total"] > 0
    other = _dish(db, "R002", any=lambda d: True)
    assert client.post(f"/api/groups/{code}/items", headers=veg, json={"dish_id": other.id}).status_code == 422


def test_a_stricter_newcomer_flags_and_only_the_host_removes(client, db, host):
    code = _room(client, host)
    a = _join(client, code, "Arjun")
    nonveg = _dish(db, "R001", nv=lambda d: d.veg_type == "nonveg")
    client.post(f"/api/groups/{code}/items", headers=a, json={"dish_id": nonveg.id})
    b = _join(client, code, "Bina", diet="veg")
    st = client.get(f"/api/groups/{code}", headers=host).json()
    item = st["items"][0]
    assert item["flagged"] and item["flagged_by"] == "Bina" and st["flagged_count"] == 1  # flagged, not removed
    assert client.delete(f"/api/groups/{code}/items/{item['id']}", headers=b).status_code == 403
    assert client.post(f"/api/groups/{code}/checkout", headers=host).json()["error"]["code"] == "FLAGS_WAITING"
    st = client.delete(f"/api/groups/{code}/items/{item['id']}", headers=host).json()  # the host confirms
    assert st["items"] == []


def test_limits_eight_people_and_expiry(client, db, host):
    code = _room(client, host)
    for i in range(7):
        _join(client, code, f"P{i}")
    r = client.post(f"/api/groups/{code}/join", json={"name": "Ninth", "diet": "veg"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ROOM_FULL"
    code2 = _room(client, host)
    room = db.get(GroupRoom, code2)
    room.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    r = client.post(f"/api/groups/{code2}/join", json={"name": "Late", "diet": "veg"})
    assert r.json()["error"]["code"] == "ROOM_EXPIRED"


def test_split_budget_combo_upi_and_checkout_through_the_gate(client, db, host):
    code = _room(client, host, budget=1500, upi_id="host.name@okbank")
    m1 = _join(client, code, "Kiran", diet="veg")
    _join(client, code, "Meena", diet="jain")
    added = client.post(f"/api/groups/{code}/combo", headers=host).json()
    assert added["added"] == 3 and len(added["items"]) == 3
    st = client.get(f"/api/groups/{code}", headers=m1).json()
    assert sum(s["amount"] for s in st["split"]) == st["total"] and st["total"] <= 1500
    kiran = next(s for s in st["split"] if s["name"] == "Kiran")
    assert kiran["upi_link"].startswith("upi://pay?pa=host.name%40okbank") and f"am={kiran['amount']}" in kiran["upi_link"]
    assert st["upi_id"] is None and st["has_upi"]  # members see the link, not the settings
    assert client.post(f"/api/groups/{code}/combo", headers=m1).status_code == 403  # host only
    cart = client.post(f"/api/groups/{code}/checkout", headers=host).json()
    assert cart["bill"]["total"] == st["total"]
    # the order still needs the normal preview and confirmation id: nothing was placed yet
    assert client.get("/api/orders", headers=host).json() == []
    pv = client.post("/api/orders/preview", headers=host, json={}).json()
    order = client.post("/api/orders", headers=host, json={"confirmation_id": pv["confirmation_id"]}).json()
    assert client.post(f"/api/groups/{code}/placed", headers=host, json={"order_id": order["order_id"]}).json()["status"] == "ordered"
    assert client.get(f"/api/groups/{code}", headers=m1).json()["order_id"] == order["order_id"]
    r = client.post(f"/api/groups/{code}/items", headers=m1, json={"dish_id": st["items"][0]["dish_id"]})
    assert r.json()["error"]["code"] == "ROOM_ORDERED"


def test_over_budget_checkout_is_refused_not_relaxed(client, db, host):
    code = _room(client, host, budget=200)
    m = _join(client, code, "Dev")
    dish = client.get(f"/api/groups/{code}/menu", headers=m).json()["dishes"][0]
    client.post(f"/api/groups/{code}/items", headers=m, json={"dish_id": dish["dish_id"], "quantity": 3})
    r = client.post(f"/api/groups/{code}/checkout", headers=host)
    assert r.json()["error"]["code"] == "OVER_GROUP_BUDGET"
    assert client.get("/api/cart", headers=host).json()["items"] == []


def test_closed_restaurant_and_assistant_keys(client, db, settings, host):
    r = client.post("/api/groups", headers=host, json={"restaurant_id": "R013"})
    assert r.json()["error"]["code"] == "RESTAURANT_CLOSED"
    from app.models import User
    from app.services import users
    user = db.get(User, client.get("/api/me", headers=host).json()["id"])
    token, _ = users.issue_token(db, settings, user, kind="mcp", scopes=["read", "order"], ttl_hours=1, client_name="App")
    db.commit()
    app_h = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/groups", headers=app_h, json={"restaurant_id": "R001"}).status_code == 403
    code = _room(client, host)
    assert client.get(f"/api/groups/{code}", headers=app_h).status_code == 403  # an app key is not the host


def test_events_stream_sends_only_the_version(client, host):
    code = _room(client, host)
    with client.stream("GET", f"/api/groups/{code}/events", params={"max_seconds": 1}) as r:
        body = "".join(r.iter_text())
    assert "event: version" in body and '"version": 1' in body.replace('"version":1', '"version": 1')
    assert "Ravi" not in body and "allergens" not in body

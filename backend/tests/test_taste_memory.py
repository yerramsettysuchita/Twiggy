"""Taste memory (G2): "your usual" can be switched off and erased, and an assistant can do neither.

Off = order_history answers as if there were no history (same schema, so MCP's contract does not move).
Erase = memory starts again from now; the orders themselves stay (bills, invoices, refunds)."""

from app.models import User
from app.services import users


def _order(client, h, dish="D0001", qty=1):
    assert client.post("/api/cart/items", headers=h,
                       json={"dish_id": dish, "quantity": qty, "replace_cart": True}).status_code == 200
    cid = client.post("/api/orders/preview", headers=h).json()["confirmation_id"]
    r = client.post("/api/orders", headers=h, json={"confirmation_id": cid, "acknowledge_high_value": True})
    assert r.status_code == 200, r.text
    return r.json()["order_id"]


def _usual(client, h):
    return client.get("/api/me/order-history", headers=h).json()


def test_on_by_default_and_usual_counts_orders(client, new_user):
    _, h = new_user(city="Bengaluru", budget=5000)
    assert client.get("/api/me", headers=h).json()["remember_taste"] is True
    _order(client, h, "D0001", 2)
    hist = _usual(client, h)
    assert hist["usual"][0]["dish_id"] == "D0001" and hist["usual"][0]["times"] == 2


def test_switched_off_means_no_usual_but_orders_stay(client, new_user):
    _, h = new_user(city="Bengaluru", budget=5000)
    oid = _order(client, h)
    me = client.patch("/api/me", headers=h, json={"remember_taste": False}).json()
    assert me["remember_taste"] is False
    hist = _usual(client, h)
    assert hist["orders"] == [] and hist["usual"] == [] and "Taste memory is off" in hist["note"]
    assert any(o["order_id"] == oid for o in client.get("/api/orders", headers=h).json())  # the record stays
    client.patch("/api/me", headers=h, json={"remember_taste": True})
    assert _usual(client, h)["usual"][0]["dish_id"] == "D0001"  # switching back on brings it back


def test_erase_forgets_past_orders_and_learns_again(client, new_user):
    _, h = new_user(city="Bengaluru", budget=5000)
    first = _order(client, h, "D0001")
    _order(client, h, "D0002")
    r = client.post("/api/me/taste/erase", headers=h)
    assert r.status_code == 200 and r.json()["orders_forgotten"] == 2
    assert _usual(client, h)["usual"] == []
    assert any(o["order_id"] == first for o in client.get("/api/orders", headers=h).json())  # not deleted
    assert client.get(f"/api/orders/{first}", headers=h).status_code == 200
    _order(client, h, "D0003")
    assert [u["dish_id"] for u in _usual(client, h)["usual"]] == ["D0003"]
    assert client.post("/api/me/taste/erase", headers=h).json()["orders_forgotten"] == 1


def test_assistant_tokens_cannot_switch_or_erase(client, db, settings, new_user):
    _, h = new_user(city="Bengaluru", budget=5000)
    _order(client, h)
    user = db.get(User, client.get("/api/me", headers=h).json()["id"])
    token, _ = users.issue_token(db, settings, user, kind="mcp", scopes=["read", "order"], ttl_hours=1,
                                 client_name="App")
    db.commit()
    app_h = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/me/taste/erase", headers=app_h).status_code == 403
    assert client.patch("/api/me", headers=app_h, json={"remember_taste": False}).status_code == 403
    assert _usual(client, h)["usual"] != []

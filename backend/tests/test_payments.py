"""Online payment, Razorpay TEST MODE (Addendum 8). Razorpay itself is a fake (httpx MockTransport): no test calls
the real API. Checked: the amount is the confirmation's final total; no money is asked for an order that would be
refused; "paid" needs a valid signature; one confirmation is paid once; duplicate webhooks are ignored; cancel
before pickup refunds to the source; MCP and eval tokens keep pay on delivery; the PDF invoice has the GST split.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets

import httpx
import pytest
from sqlalchemy import select

from app.models import Order, Payment
from app.services import payments

from .test_orders import _add, _err, _place, _preview, _user

KEY_ID, SECRET, WH_SECRET = "rzp_test_FAKEKEY000001", "fake-secret-for-tests", "fake-webhook-secret"
# unique per test run: the test database is shared by the whole session (and the Neon suite)
PAY1, PAY2, PAYW, PAYC = (f"pay_{n}{secrets.token_hex(5)}" for n in "12WC")
EVT = f"evt_{secrets.token_hex(5)}_"


class FakeRazorpay:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict]] = []
        self.n = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        self.calls.append((request.method, request.url.path, body))
        path = request.url.path.removeprefix("/v1")
        if request.method == "POST" and path == "/orders":
            self.n += 1
            return httpx.Response(200, json={"id": f"order_FAKE{secrets.token_hex(6)}", "amount": body["amount"],
                                             "currency": "INR", "receipt": body["receipt"], "status": "created"})
        if request.method == "GET" and path.startswith("/payments/"):
            return httpx.Response(200, json={"id": path.split("/")[2], "status": "captured"})
        if request.method == "POST" and path.endswith("/refund"):
            return httpx.Response(200, json={"id": "rfnd_FAKE1", "amount": body["amount"], "status": "processed"})
        return httpx.Response(404, json={"error": {"description": "not in the fake"}})

    def count(self, method: str, suffix: str) -> int:
        return sum(1 for m, p, _ in self.calls if m == method and p.endswith(suffix))


@pytest.fixture
def rzp(settings, monkeypatch):
    fake = FakeRazorpay()
    monkeypatch.setattr(settings, "razorpay_key_id", KEY_ID)
    monkeypatch.setattr(settings, "razorpay_key_secret", SECRET)
    monkeypatch.setattr(settings, "razorpay_webhook_secret", WH_SECRET)
    monkeypatch.setattr(payments, "TRANSPORT", httpx.MockTransport(fake))
    return fake


def _sig(order_id: str, payment_id: str) -> str:
    return hmac.new(SECRET.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()


def _pay(client, h, cid, ack=False):
    return client.post("/api/payments/order", headers=h, json={"confirmation_id": cid, "acknowledge_high_value": ack})


def _verify(client, h, oid, pid, sig=None):
    return client.post("/api/payments/verify", headers=h, json={
        "razorpay_order_id": oid, "razorpay_payment_id": pid, "razorpay_signature": sig or _sig(oid, pid)})


def _webhook(client, event: str, rzp_order_id: str, pay_id: str, event_id: str, secret: str = WH_SECRET):
    raw = json.dumps({"event": event, "payload": {"payment": {"entity": {
        "id": pay_id, "order_id": rzp_order_id, "status": "captured"}}}}).encode()
    sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return client.post("/api/payments/webhook", content=raw, headers={
        "X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": event_id, "Content-Type": "application/json"})


def test_payments_are_off_without_test_keys_and_live_keys_are_refused(client, new_user, settings, monkeypatch):
    cfg = client.get("/api/payments/config").json()
    assert cfg["enabled"] is False and cfg["key_id"] is None and "pay on delivery" in cfg["status"]
    h = _user(new_user)
    _add(client, h, replace=True)
    cid = _preview(client, h)["confirmation_id"]
    assert _pay(client, h, cid).status_code == 503
    monkeypatch.setattr(settings, "razorpay_key_id", "rzp_live_SOMETHING")
    monkeypatch.setattr(settings, "razorpay_key_secret", "x")
    cfg = client.get("/api/payments/config").json()
    assert cfg["enabled"] is False and "only Razorpay TEST keys" in cfg["status"]
    assert _err(_pay(client, h, cid))["code"] == "PAYMENTS_OFF"


def test_amount_is_the_confirmed_final_total_and_one_confirmation_is_one_payment(client, new_user, rzp):
    cfg = client.get("/api/payments/config").json()
    assert cfg["enabled"] and cfg["key_id"] == KEY_ID and cfg["label"] == "Test mode"
    assert SECRET not in json.dumps(cfg)
    h = _user(new_user)
    _add(client, h, "D0001", 2, replace=True)
    p = _preview(client, h)
    r = _pay(client, h, p["confirmation_id"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["amount"] == p["bill"]["total"] and body["status"] == "payment_pending"
    _, _, sent = rzp.calls[0]
    assert sent["amount"] == p["bill"]["total"] * 100 and sent["receipt"] == p["confirmation_id"]
    again = _pay(client, h, p["confirmation_id"]).json()
    assert again["razorpay_order_id"] == body["razorpay_order_id"] and rzp.count("POST", "/orders") == 1


def test_no_money_is_asked_for_an_order_that_would_be_refused(client, new_user, rzp):
    h = _user(new_user, budget=500)
    _add(client, h, "D0001", 12, replace=True)  # over Rs 2000 and over the budget
    cid = _preview(client, h)["confirmation_id"]
    assert _err(_pay(client, h, cid))["code"] == "ASK_USER_AGAIN"
    assert rzp.count("POST", "/orders") == 0
    assert _pay(client, h, cid, ack=True).status_code == 200  # after the second yes
    h2 = _user(new_user)
    _add(client, h2, "D0001", 1, replace=True)
    cid2 = _preview(client, h2)["confirmation_id"]
    _add(client, h2, "D0001", 3, replace=True)  # the cart changed after the preview
    assert _err(_pay(client, h2, cid2))["code"] == "CART_CHANGED"
    assert rzp.count("POST", "/orders") == 1


def test_paid_only_with_a_valid_signature_then_placed_once(client, new_user, rzp, db):
    h = _user(new_user)
    _add(client, h, replace=True)
    cid = _preview(client, h)["confirmation_id"]
    oid = _pay(client, h, cid).json()["razorpay_order_id"]
    bad = _verify(client, h, oid, PAY1, sig="0" * 64)
    assert bad.status_code == 409 and _err(bad)["code"] == "PAYMENT_SIGNATURE_INVALID"
    assert db.scalar(select(Payment).where(Payment.rzp_order_id == oid)).status == "payment_pending"
    assert not db.scalar(select(Order).where(Order.confirmation_id == cid))
    ok = _verify(client, h, oid, PAY1)
    assert ok.status_code == 200, ok.text
    order = ok.json()["order"]
    assert ok.json()["status"] == "paid" and order["payment_method"] == "online" and order["payment_status"] == "paid"
    twice = _verify(client, h, oid, PAY1).json()
    assert twice["order"]["order_id"] == order["order_id"]
    assert len(db.scalars(select(Order).where(Order.confirmation_id == cid)).all()) == 1
    # someone else's token cannot verify this payment
    other = _user(new_user)
    assert _err(_verify(client, other, oid, PAY1))["code"] == "PAYMENT_NOT_FOUND"


def test_paid_but_cart_changed_before_placing_refunds_at_once(client, new_user, rzp, db):
    h = _user(new_user)
    _add(client, h, replace=True)
    cid = _preview(client, h)["confirmation_id"]
    oid = _pay(client, h, cid).json()["razorpay_order_id"]
    _add(client, h, "D0001", 4, replace=True)  # changed in another tab while paying
    r = _verify(client, h, oid, PAY2)
    assert _err(r)["code"] == "PAID_BUT_NOT_PLACED" and rzp.count("POST", "/refund") == 1
    assert db.scalar(select(Payment).where(Payment.rzp_order_id == oid)).status == "refunded"


def test_webhook_needs_the_signature_places_a_paid_order_and_ignores_duplicates(client, new_user, rzp, db):
    h = _user(new_user)
    _add(client, h, replace=True)
    cid = _preview(client, h)["confirmation_id"]
    oid = _pay(client, h, cid).json()["razorpay_order_id"]
    forged = _webhook(client, "payment.captured", oid, PAYW, EVT + "1", secret="wrong")
    assert forged.status_code == 409 and not db.scalar(select(Order).where(Order.confirmation_id == cid))
    r = _webhook(client, "payment.captured", oid, PAYW, EVT + "2")  # the browser never came back
    assert r.json()["payment_status"] == "paid"
    order = db.scalar(select(Order).where(Order.confirmation_id == cid))
    assert order and order.payment_method == "online"
    assert _webhook(client, "payment.captured", oid, PAYW, EVT + "2").json()["duplicate"] is True
    assert _verify(client, h, oid, PAYW).json()["order"]["order_id"] == order.id  # browser returns late


def test_cancel_before_pickup_refunds_a_paid_order_to_the_source(client, new_user, rzp, db):
    h = _user(new_user)
    _add(client, h, replace=True)
    cid = _preview(client, h)["confirmation_id"]
    oid = _pay(client, h, cid).json()["razorpay_order_id"]
    order = _verify(client, h, oid, PAYC).json()["order"]
    r = client.post(f"/api/orders/{order['order_id']}/cancel", headers=h)
    body = r.json()
    assert body["refund_status"] == "REFUNDED_TO_SOURCE" and "original payment method" in body["message"]
    _, _, refund = next(c for c in rzp.calls if c[1].endswith("/refund"))
    assert refund["amount"] == order["bill"]["total"] * 100
    assert client.get(f"/api/orders/{order['order_id']}", headers=h).json()["payment_status"] == "refunded"


def test_pay_on_delivery_stays_the_default_even_with_payments_on(client, new_user, rzp):
    h = _user(new_user)
    _add(client, h, replace=True)
    out = _place(client, h, _preview(client, h)["confirmation_id"]).json()
    assert out["payment_method"] == "pay_on_delivery" and out["payment_status"] is None
    assert rzp.calls == []  # placing an order never touches the payment provider


def test_invoice_pdf_has_the_gst_split_and_is_owner_only(client, new_user, db):
    from app.services import invoice
    h = _user(new_user)
    _add(client, h, "D0001", 2, replace=True)
    oid = _place(client, h, _preview(client, h)["confirmation_id"]).json()["order_id"]
    r = client.get(f"/api/orders/{oid}/invoice.pdf", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF-1.4") and r.content.rstrip().endswith(b"%%EOF")
    assert b"CGST on food 2.5%" in r.content and b"SGST on delivery 9%" in r.content and b"ORDER RECEIPT" in r.content
    order = db.get(Order, oid)
    from app.models import Restaurant
    rows = {left: right for left, right, _ in invoice.lines_for(order, db.get(Restaurant, order.restaurant_id))}
    halves = sum(float(rows[k].removeprefix("Rs ").replace(",", "")) for k in rows if k.startswith(("CGST", "SGST")))
    assert halves == order.gst_food + order.gst_delivery
    assert client.get(f"/api/orders/{oid}/invoice.pdf", headers=_user(new_user)).status_code == 404


PAYA, PAYR = (f"pay_{n}{secrets.token_hex(5)}" for n in "AR")


def test_started_online_then_placed_to_pay_on_delivery_says_so_everywhere(client, new_user, rzp, db):
    """Owner audit P0.1: the activity log said pay_online while the order said pay on delivery. The attempt is now
    closed as abandoned when the order is placed for cash, and the order page says it in plain words."""
    h = _user(new_user)
    _add(client, h, replace=True)
    cid = _preview(client, h)["confirmation_id"]
    oid = _pay(client, h, cid).json()["razorpay_order_id"]  # Checkout opened, then closed without paying
    order = _place(client, h, cid).json()
    assert order["payment_method"] == "pay_on_delivery" and order["payment_reference"] is None
    assert "started but not completed" in order["payment_note"]
    assert db.scalar(select(Payment).where(Payment.rzp_order_id == oid)).status == "abandoned"
    trail = client.get("/api/me/audit?limit=20", headers=h).json()
    assert any(e["tool"] == "pay_online_abandoned" for e in trail)
    # if Razorpay later reports the money captured after all, the order is marked paid online, never a second order
    _webhook(client, "payment.captured", oid, PAYA, EVT + "A")
    again = client.get(f"/api/orders/{order['order_id']}", headers=h).json()
    assert again["payment_method"] == "online" and again["payment_reference"] == PAYA and again["payment_note"] is None
    assert len(db.scalars(select(Order).where(Order.confirmation_id == cid)).all()) == 1


def test_a_paid_order_shows_its_razorpay_payment_id(client, new_user, rzp):
    h = _user(new_user)
    _add(client, h, replace=True)
    cid = _preview(client, h)["confirmation_id"]
    oid = _pay(client, h, cid).json()["razorpay_order_id"]
    order = _verify(client, h, oid, PAYR).json()["order"]
    assert order["payment_reference"] == PAYR and order["payment_note"] is None
    assert client.get(f"/api/orders/{order['order_id']}", headers=h).json()["payment_reference"] == PAYR


def test_one_tap_checkout_refuses_a_bill_other_than_the_one_tapped(client, new_user, db):
    """Owner audit P0.3: the web's single "Place order and pay Rs X" tap is the approval of exactly X. The server
    issues no confirmation for any other total; the usual confirmation rules then guard the rest."""
    from app.models import Confirmation
    h = _user(new_user)
    _add(client, h, replace=True)
    total = client.get("/api/cart", headers=h).json()["bill"]["total"]
    before = db.query(Confirmation).count()
    r = client.post("/api/orders/preview", headers=h, json={"expected_total": total + 1})
    assert r.status_code == 409 and _err(r)["code"] == "BILL_CHANGED" and _err(r)["details"]["total_now"] == total
    assert db.query(Confirmation).count() == before
    ok = client.post("/api/orders/preview", headers=h, json={"expected_total": total}).json()
    assert ok["bill"]["total"] == total
    assert _place(client, h, ok["confirmation_id"]).json()["bill"]["total"] == total

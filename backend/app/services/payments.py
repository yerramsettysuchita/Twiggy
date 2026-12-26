"""Online payment, Razorpay TEST MODE only (Addendum 8). Pay on delivery stays the default everywhere, and MCP
place_order never needs a payment.

Flow (web app only):
  1. create_payment(confirmation_id): the SAME checks place_order runs (expiry, cart still matching the preview,
     price promise, high-value re-confirmation) run first, so money is never taken for an order that would be
     refused. A Razorpay order is created for exactly the confirmation's final total, receipt = confirmation id.
     One payment per confirmation: asking again returns the same Razorpay order.
  2. The browser opens Razorpay Checkout. Its success callback is NOT trusted on its own.
  3. verify_payment: HMAC-SHA256("<order_id>|<payment_id>", key secret) must equal the signature Razorpay gave
     the browser. Only then is the payment "paid" and the order placed (place_order, idempotent per confirmation).
  4. webhook: HMAC-SHA256(raw body, webhook secret) must match X-Razorpay-Signature; each event id is handled
     once (payment_events). payment.captured places the order too if the browser never came back.
  5. Cancel before pickup on a paid order: a full refund to the source through Razorpay's refund API.
If placing fails after the money is taken (the cart changed in another tab), the payment is refunded at once.
Tests never call Razorpay: they pass an httpx MockTransport (TRANSPORT below).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets

import httpx
from sqlalchemy import select

from ..config import Settings
from ..db import utcnow
from ..models import Order, Payment, PaymentEvent, User
from ..schemas import PlaceOrderIn
from ..server_timing import external
from . import audit, orders
from .context import Ctx
from .errors import Refusal, ServiceError

RAZORPAY_API = "https://api.razorpay.com/v1"
TEST_LABEL = "Test mode"  # shown once, beside the checkout in the pay sheet (Razorpay adds its own banner)
TRANSPORT: httpx.BaseTransport | None = None  # tests set an httpx.MockTransport; None = the real network


class PaymentsOff(ServiceError):
    http_status = 503


def _client(settings: Settings) -> httpx.Client:
    return httpx.Client(base_url=RAZORPAY_API, auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
                        timeout=httpx.Timeout(8.0, connect=3.0), transport=TRANSPORT)


def _require_test_mode(settings: Settings) -> None:
    if not settings.payments_enabled:  # also refuses any rzp_live_ key
        raise PaymentsOff("PAYMENTS_OFF", f"Online payment is off on this server ({settings.payments_status}). "
                                          "Choose pay on delivery.")


def signature_ok(secret: str, message: bytes, signature: str) -> bool:
    expected = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return bool(signature) and hmac.compare_digest(expected, signature)


def config(settings: Settings) -> dict:
    """Public: what the pay sheet needs. The key id is public by design (Checkout needs it); the secret never leaves."""
    return {"enabled": settings.payments_enabled, "mode": "test", "label": TEST_LABEL,
            "key_id": settings.razorpay_key_id.strip() if settings.payments_enabled else None,
            "status": settings.payments_status}


def _out(p: Payment, settings: Settings, order=None) -> dict:
    return {"payment_id": p.id, "status": p.status, "amount": p.amount, "currency": p.currency,
            "razorpay_order_id": p.rzp_order_id, "key_id": settings.razorpay_key_id.strip(),
            "order_id": p.order_id, "label": TEST_LABEL, "order": order}


def create_payment(ctx: Ctx, confirmation_id: str, acknowledge_high_value: bool = False) -> dict:
    _require_test_mode(ctx.settings)
    tool, cid = "pay_online", confirmation_id.strip()
    args = {"confirmation_id": cid, "acknowledge_high_value": acknowledge_high_value}
    conf = orders.own_confirmation(ctx, cid, tool, args)
    if conf.used_at is not None:
        raise Refusal("CONFIRMATION_USED", "This order is already placed; nothing more to pay.",
                      details={"order_id": conf.order_id})
    existing = ctx.db.scalar(select(Payment).where(Payment.confirmation_id == cid))
    if existing and existing.status in ("payment_pending", "paid"):
        return _out(existing, ctx.settings)  # one confirmation, one payment
    # Same checks as place_order, before any money moves; raises the same refusals (ASK_USER_AGAIN etc.)
    orders.check_before_order(ctx, conf, PlaceOrderIn(confirmation_id=cid,
                                                      acknowledge_high_value=acknowledge_high_value), tool, args)
    with _client(ctx.settings) as http:
        r = http.post("/orders", json={"amount": conf.total * 100, "currency": "INR", "receipt": cid,
                                       "notes": {"confirmation_id": cid, "mode": "twiggy, razorpay test mode"}})
    if r.status_code != 200:
        raise PaymentsOff("PAYMENT_PROVIDER_ERROR", "Razorpay did not create the payment. Choose pay on delivery or "
                                                    "try again.", details={"status": r.status_code})
    rzp = r.json()
    if existing:  # a failed earlier attempt: reuse the row for the new Razorpay order
        p = existing
        p.rzp_order_id, p.rzp_payment_id, p.status, p.failure_reason = rzp["id"], None, "payment_pending", None
    else:
        p = Payment(id="pmt_" + secrets.token_hex(8), user_id=ctx.user.id, confirmation_id=cid, amount=conf.total,
                    rzp_order_id=rzp["id"], status="payment_pending")
        ctx.db.add(p)
    p.acknowledge_high_value = acknowledge_high_value
    audit.record(ctx, tool, args, confirmation_id=cid, details={"amount": conf.total, "payment_id": p.id})
    ctx.db.commit()
    return _out(p, ctx.settings)


def close_pending(ctx: Ctx, confirmation_id: str) -> None:
    """The order was placed to be paid on delivery while an online payment for the same bill was still open (the
    Checkout window was closed, or its test QR could not be paid): close that attempt as "abandoned", so the activity
    log, the order page and the payment row all say the same thing. If Razorpay later reports the money as captured
    after all, the webhook still marks the order paid online (see handle_webhook)."""
    # every attempt of this user still open: the web makes a fresh preview per tap, so an attempt may belong to an
    # earlier confirmation of the same cart. Safe: a late capture on one of those cannot place a second order (that
    # confirmation no longer matches the emptied cart), so _place_paid refunds it at once.
    open_ = ctx.db.scalars(select(Payment).where(Payment.user_id == ctx.user.id,
                                                 Payment.status == "payment_pending")).all()
    for p in open_:
        p.status, p.failure_reason = "abandoned", f"not completed; placed to pay on delivery with {confirmation_id}"
        audit.record(ctx, "pay_online_abandoned", {"confirmation_id": p.confirmation_id},
                     confirmation_id=p.confirmation_id, details={"payment_id": p.id, "placed_with": confirmation_id})
    if open_:
        ctx.db.commit()


def _capture_if_needed(settings: Settings, p: Payment) -> None:
    """Accounts without auto-capture leave a test payment "authorized"; capture it so a refund is possible."""
    with external(), _client(settings) as http:
        r = http.get(f"/payments/{p.rzp_payment_id}")
        if r.status_code == 200 and r.json().get("status") == "authorized":
            http.post(f"/payments/{p.rzp_payment_id}/capture", json={"amount": p.amount * 100, "currency": "INR"})


def _refund(settings: Settings, p: Payment, why: str) -> None:
    with external(), _client(settings) as http:
        r = http.post(f"/payments/{p.rzp_payment_id}/refund", json={"amount": p.amount * 100, "notes": {"why": why}})
    if r.status_code == 200:
        p.status, p.refund_id, p.refunded_at = "refunded", r.json().get("id"), utcnow()
    else:
        p.failure_reason = f"refund failed (HTTP {r.status_code}); retry from the dashboard"[:200]


def _place_paid(ctx: Ctx, p: Payment) -> dict:
    """Paid: place the order (idempotent per confirmation). If it cannot be placed any more, refund at once."""
    try:
        out = orders.place_order(ctx, PlaceOrderIn(confirmation_id=p.confirmation_id,
                                                   acknowledge_high_value=p.acknowledge_high_value))
    except ServiceError as e:
        _refund(ctx.settings, p, f"order could not be placed: {e.code}")
        ctx.db.commit()
        raise Refusal("PAID_BUT_NOT_PLACED", f"The order could not be placed ({e.message}) so the payment was "
                                             "refunded in full.", details={"refund_status": p.status}) from e
    order = ctx.db.get(Order, out.order_id)
    order.payment_method, order.payment_id = "online", p.id  # also when it was first placed to pay on delivery
    p.order_id = order.id
    ctx.db.commit()
    return orders.order_out(ctx, order).model_dump()


def verify_payment(ctx: Ctx, rzp_order_id: str, rzp_payment_id: str, signature: str) -> dict:
    _require_test_mode(ctx.settings)
    p = ctx.db.scalar(select(Payment).where(Payment.rzp_order_id == rzp_order_id))
    if p is None or p.user_id != ctx.user.id:
        raise Refusal("PAYMENT_NOT_FOUND", "No payment of yours with this Razorpay order.")
    if not signature_ok(ctx.settings.razorpay_key_secret, f"{rzp_order_id}|{rzp_payment_id}".encode(), signature):
        audit.record(ctx, "pay_online_verify", {"razorpay_order_id": rzp_order_id}, outcome="blocked",
                     details={"reason": "bad signature"})
        ctx.db.commit()
        raise Refusal("PAYMENT_SIGNATURE_INVALID", "The payment could not be verified, so nothing was placed.")
    if p.status == "paid" and p.order_id:  # the webhook (or a double click) got here first
        return _out(p, ctx.settings, orders.order_out(ctx, ctx.db.get(Order, p.order_id)).model_dump())
    p.rzp_payment_id, p.status, p.paid_at = rzp_payment_id, "paid", utcnow()
    ctx.db.commit()
    _capture_if_needed(ctx.settings, p)
    order = _place_paid(ctx, p)
    return _out(p, ctx.settings, order)


def handle_webhook(db, settings: Settings, raw: bytes, signature: str, event_id: str) -> dict:
    if not settings.razorpay_webhook_secret.strip() or not signature_ok(settings.razorpay_webhook_secret, raw, signature):
        raise Refusal("WEBHOOK_SIGNATURE_INVALID", "Signature check failed.")
    body = json.loads(raw)
    event = body.get("event", "")
    event_id = event_id or hashlib.sha256(raw).hexdigest()
    if db.get(PaymentEvent, event_id):
        return {"ok": True, "duplicate": True}
    db.add(PaymentEvent(event_id=event_id, event=event[:40]))
    db.commit()
    ent = (body.get("payload", {}).get("payment") or {}).get("entity") or {}
    p = db.scalar(select(Payment).where(Payment.rzp_order_id == ent.get("order_id"))) if ent else None
    if p is None:
        return {"ok": True, "ignored": event}
    ctx = Ctx(db=db, user=db.get(User, p.user_id), settings=settings, actor="system", token_kind="session")
    if event == "payment.captured" and p.status in ("payment_pending", "failed", "abandoned"):
        p.rzp_payment_id, p.status, p.paid_at = ent.get("id"), "paid", utcnow()
        db.commit()
        if not p.order_id:
            try:
                _place_paid(ctx, p)
            except ServiceError:
                pass  # refunded inside _place_paid
    elif event == "payment.failed" and p.status == "payment_pending":
        p.status = "failed"
        p.failure_reason = ((ent.get("error_description") or "payment failed") + "")[:200]
        db.commit()
    elif event in ("refund.processed", "refund.created") and p.status == "paid":
        p.status, p.refunded_at = "refunded", utcnow()
        db.commit()
    return {"ok": True, "event": event, "payment_status": p.status}


def refund_for_cancel(ctx: Ctx, order: Order) -> str | None:
    """Cancel before pickup on an order paid online: refund to the source. Returns the refund status to show."""
    if order.payment_method != "online" or not order.payment_id:
        return None
    p = ctx.db.get(Payment, order.payment_id)
    if p is None or p.status != "paid":
        return None
    if not ctx.settings.payments_enabled:
        p.failure_reason = "refund pending: payments are switched off on this server"
        return "REFUND_PENDING"
    _refund(ctx.settings, p, "cancelled before pickup")
    return "REFUNDED_TO_SOURCE" if p.status == "refunded" else "REFUND_PENDING"

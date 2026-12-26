"""Sending notifications (Addendum 2). The rules (backend/notifications/rules.py) decide in code; this module
delivers on the channels they allow and stores one row per channel with its reason.

- In-app: always a row in `notifications` (GET /api/notifications).
- Web push: only if the user subscribed AND VAPID keys are set; sent with pywebpush (RFC 8291 encryption). A dead
  subscription (404/410 from the push service) is deleted.
- Email: essentials only, and only if the user added "email" to their channels (rules.decide enforces both).
- A failure on push or email never breaks the order that triggered it: the in-app row is already stored.
- Push and real email are sent after the transaction commits, on a background thread (services/background.py), so
  placing or cancelling an order never waits for a push service or an email provider. A web_push row therefore
  means "sent to every subscribed browser", not "the browser showed it".
Order status is computed on read, so status notifications are too: catch_up() runs when orders or notifications
are read, and sends one notification per newly reached status (orders.notified_status remembers the last one).
Two reads at the same moment can both see the old notified_status, so each status notification also carries a
dedupe_key ("<order id>:<status>:<type>") with a unique constraint per channel. The in-app row is inserted first, in
a savepoint: the request that loses the race gets an IntegrityError there and sends nothing (no push, no email).
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from notifications import decide, get_prefs, render

from ..config import Settings
from ..models import Notification, Order, PushSubscription, Restaurant, User
from ..server_timing import external
from . import mailer
from .background import after_commit

log = logging.getLogger("twiggy.notify")
IST = timezone(timedelta(hours=5, minutes=30))
STATUS_TYPES = {"ACCEPTED": "order_accepted", "PREPARING": "order_preparing",
                "OUT_FOR_DELIVERY": "order_out_for_delivery", "DELIVERED": "order_delivered"}
ORDER = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def _prefs_dict(p) -> dict:
    return {"tone": p.tone, "quiet_start": p.quiet_start, "quiet_end": p.quiet_end,
            "promo_daily_cap": p.promo_daily_cap, "type_toggles": dict(p.type_toggles or {}),
            "channels": list(p.channels or ["in_app"])}


def _promos_today(db: Session, user_id: int, now_ist: datetime) -> int:
    start = now_ist.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)  # aware: UTCDateTime
    return db.scalar(select(func.count()).select_from(Notification).where(
        Notification.user_id == user_id, Notification.priority == "promo", Notification.channel == "in_app",
        Notification.created_at >= start)) or 0


PUSH_TIMEOUT_S = 5  # per browser, on the background thread


def _push(db: Session, settings: Settings, user_id: int, payload: dict) -> int:
    """Queue one push per subscribed browser, sent after the commit. Returns how many were queued."""
    if not (settings.vapid_private_key.strip() and settings.vapid_public_key.strip()):
        return 0
    subs = [(s.id, s.endpoint, s.p256dh, s.auth)
            for s in db.scalars(select(PushSubscription).where(PushSubscription.user_id == user_id)).all()]
    if subs:
        after_commit(db, _send_pushes, db.get_bind(), settings, subs, payload)
    return len(subs)


def _send_pushes(bind, settings: Settings, subs: list[tuple], payload: dict) -> None:
    from pywebpush import WebPushException, webpush  # imported only when push is configured

    dead: list[int] = []
    for sub_id, endpoint, p256dh, auth in subs:
        try:
            with external():
                webpush(subscription_info={"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}},
                        data=json.dumps(payload), vapid_private_key=settings.vapid_private_key,
                        vapid_claims={"sub": settings.vapid_subject or "mailto:noreply@example.com"},
                        timeout=PUSH_TIMEOUT_S)
        except WebPushException as e:
            if getattr(e.response, "status_code", None) in (404, 410):
                dead.append(sub_id)  # the browser unsubscribed or the subscription expired
            log.warning("web push failed: %s", type(e).__name__)
        except Exception as e:  # noqa: BLE001 - a push failure must never break anything
            log.warning("web push failed: %s", type(e).__name__)
    if dead:
        with Session(bind) as db:
            for sub_id in dead:
                row = db.get(PushSubscription, sub_id)
                if row is not None:
                    db.delete(row)
            db.commit()


def _claim(db: Session, row: Notification) -> bool:
    """Store a deduplicated row inside a savepoint. False when another request already stored the same key."""
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
        return True
    except IntegrityError:
        return False


def notify(db: Session, settings: Settings, user: User, type_: str, dedupe_key: str | None = None,
           **params) -> list[Notification]:
    """Decide, render, deliver and store. Returns the rows stored (empty when the rules said no, or when
    `dedupe_key` was already used: then this event was notified before and nothing is sent again)."""
    prefs = get_prefs(db, user.id)
    pd = _prefs_dict(prefs)
    now_ist = datetime.now(IST)
    decision = decide(type_, pd, now_ist.time(), _promos_today(db, user.id, now_ist))
    if not decision.deliver:
        return []
    msg = render(type_, pd["tone"] if pd["tone"] != "off" else "off", **params)
    rows = []
    channels = list(decision.channels)
    if dedupe_key:  # claim the event first, on the in-app row, before anything leaves the server
        channels.sort(key=lambda c: c != "in_app")
    for channel in channels:
        if channel == "web_push" and not _push(db, settings, user.id, {"title": msg["title"], "body": msg["body"],
                                                                         "url": msg["deep_link"] or "/"}):
            continue
        if channel == "email":
            if user.is_eval:
                continue
            try:
                mailer.send_soon(db, settings, user.email, msg["title"], f"{msg['body']}\n\nWhy you got this: "
                                                                          f"{msg['reason']}")
            except Exception as e:  # noqa: BLE001
                log.warning("notification email failed: %s", type(e).__name__)
                continue
        row = Notification(user_id=user.id, type=type_, priority=msg["priority"], title=msg["title"][:160],
                           body=msg["body"], deep_link=msg["deep_link"], channel=channel,
                           reason=f"{msg['reason']} ({decision.reason})"[:300], dedupe_key=dedupe_key)
        if dedupe_key:
            if not _claim(db, row):
                if channel == "in_app":
                    return []  # another request already notified this event: send nothing at all
                continue
        else:
            db.add(row)
        rows.append(row)
    db.flush()
    return rows


def catch_up(db: Session, settings: Settings, user: User, order: Order, status: str, eta_label: str | None) -> None:
    """One notification per newly reached status of an order, computed on read like the status itself."""
    if status == "CANCELLED" or status not in ORDER:
        return
    last = order.notified_status or "PLACED"
    if ORDER.index(status) <= ORDER.index(last):
        return
    r = db.get(Restaurant, order.restaurant_id)
    for st in ORDER[ORDER.index(last) + 1: ORDER.index(status) + 1]:
        notify(db, settings, user, STATUS_TYPES[st], dedupe_key=f"{order.id}:{st}:{STATUS_TYPES[st]}",
               order_id=order.id, restaurant=r.name, eta=eta_label or "a few min")
    order.notified_status = status


def welcome(db: Session, settings: Settings, user: User) -> list[Notification]:
    """Once per account, when it becomes real (the email is confirmed): never on a later login. The dedupe key
    is unique per channel in the database, so even two confirmations racing each other store one welcome."""
    if user.is_eval:
        return []
    first = (user.name or "").split()[0] if (user.name or "").split() else "there"
    return notify(db, settings, user, "welcome", dedupe_key=f"welcome:{user.id}", name=first)

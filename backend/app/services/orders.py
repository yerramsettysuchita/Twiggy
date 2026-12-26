"""Ordering engine: preview_order, place_order, track_order, cancel_order, history,
report_issue, allergy card and order replay.

Why the confirmation id lives in code
-------------------------------------
A prompt can ask a model to wait for "yes"; only code can make ordering impossible
without it. preview_order stores a confirmation row on the server, bound to:
  - the user (another user's id is "not found"),
  - a SHA-256 hash of the exact cart (items, quantities, unit prices, restaurant),
  - every unit price (price promise) and the final total,
  - a 10 minute expiry, and single use.
place_order takes ONLY that id (+ an explicit high value acknowledgement). It has no
address, item or price arguments, so nothing the model writes can change what is ordered
or where it goes. If anything changed since the preview, the id stops working and the
agent must preview again and ask again.
"""

from __future__ import annotations

import logging

import math
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import NoReturn

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .notes import checked_note
from ..db import utcnow
from ..models import AuditEvent, Cart, Confirmation, Order, OrderIssue, OrderItem, Payment, Restaurant
from ..schemas import (
    AddToCartIn, AllergyCard, Bill, BillLine, CancelOut, ChatIn, DeliveryDetailView, EtaRange, HistoryOrder, IssueIn,
    IssueOut, ItemNote, OrderHistoryOut, OrderOut, OrderView, PlaceOrderIn, PreviewIn, PreviewOut, PreviewView, PriceChange, RatingIn, ReorderOut, ReorderView, ReplayOut,
    ReplayStep, RiderPosition, TimelineStep, TipIn, TriageOut,
)
from . import audit, delivery, injection, schedule, triage
from .billing import DELIVERY_FEE_RULE, NOT_CHARGED, compute_bill, make_line
from .cart import _cart, cart_hash, spend_check
from .catalog import deliverability, distance_km, profiles_for, verdict
from .context import Ctx
from .errors import InvalidInput, NotFound, Refusal, ServiceError
from .geo import eta_label, eta_range, travel_minutes

STATUSES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CANCELLABLE = {"PLACED", "ACCEPTED", "PREPARING"}
_DIET_TEXT = {
    "veg": "vegetarian: no meat, fish or egg",
    "eggetarian": "eggetarian: no meat or fish; egg is fine",
    "jain": "Jain: no meat, fish, egg, onion, garlic or root vegetables",
    "nonveg": "no diet restriction",
}

log = logging.getLogger("twiggy.orders")


def _fail(ctx: Ctx, tool: str, args: dict, err: ServiceError, *, outcome: str = "blocked",
          confirmation_id: str | None = None, order_id: str | None = None, private: bool = False) -> NoReturn:
    ev = audit.record(ctx, tool, args, outcome=outcome, blocked_reason=f"{err.code}: {err.message}",
                      confirmation_id=confirmation_id, details={"code": err.code})
    ev.order_id, ev.private = order_id, private
    ctx.db.commit()
    raise err


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


# ---------- validation shared by preview and place ----------

def _validate_cart(ctx: Ctx, cart: Cart | None, tool: str, args: dict, conf_id: str | None = None):
    """Everything that must be true to order right now. Returns (restaurant, km, bill)."""
    if cart is None or not cart.items:
        _fail(ctx, tool, args, Refusal("CART_EMPTY", "Your cart is empty.",
                                       next_step="Add dishes with add_to_cart first."), confirmation_id=conf_id)
    r: Restaurant = cart.restaurant
    profiles = profiles_for(ctx)
    unsafe = []
    for it in cart.items:
        v = verdict(profiles, it.dish)
        if not v.safe:
            unsafe.append({"dish_id": it.dish_id, "name": it.dish.name, "reasons": v.reasons})
    if unsafe:
        _fail(ctx, tool, args, Refusal(
            "UNSAFE_ITEM", "Cannot order: " + ", ".join(u["name"] for u in unsafe)
            + " is not safe for your current profile.", details={"unsafe": unsafe},
            next_step="Remove the unsafe item(s) with update_cart_item (quantity 0), then preview again."),
            confirmation_id=conf_id)
    if not r.is_open:
        _fail(ctx, tool, args, Refusal("RESTAURANT_CLOSED", f"{r.name} is closed and cannot take orders.",
                                       details={"restaurant_id": r.id}), confirmation_id=conf_id)
    km = distance_km(ctx, r)
    ok, why_not = deliverability(ctx, r, km)
    if not ok:
        _fail(ctx, tool, args, Refusal("OUTSIDE_DELIVERY_AREA", f"{r.name} does not deliver to you: {why_not}.",
                                       details={"restaurant_id": r.id, "reason": "outside_delivery_area"}),
              confirmation_id=conf_id)
    lines = [make_line(it.dish_id, it.dish.name, it.dish.price, it.quantity) for it in cart.items]
    return r, km, compute_bill(lines, km)


# ---------- preview ----------

def preview_order(ctx: Ctx, p: PreviewIn | None = None) -> PreviewOut:
    p = p or PreviewIn()
    args = p.model_dump()
    cart = _cart(ctx)
    r, km, bill = _validate_cart(ctx, cart, "preview_order", args)
    if p.expected_total is not None and bill.total != p.expected_total:
        # web one-tap checkout: the tap approved exactly this total; any other bill needs a fresh look and tap
        _fail(ctx, "preview_order", args, Refusal(
            "BILL_CHANGED", f"The bill is now Rs {bill.total}, not the Rs {p.expected_total} you tapped. Nothing was "
                            "placed; check the new bill and tap again.",
            details={"expected_total": p.expected_total, "total_now": bill.total}))
    low, high = eta_range(max(it.dish.prep_minutes for it in cart.items), km, ctx.raining)
    eta_text = eta_label(low, high)
    slot = None
    if p.scheduled_for is not None:  # schedule for later (web only): the slot must be one the restaurant can honour
        slot = p.scheduled_for if p.scheduled_for.tzinfo else p.scheduled_for.replace(tzinfo=timezone.utc)
        why = schedule.check_slot(r, slot, utcnow())
        if why:
            _fail(ctx, "preview_order", args, Refusal(
                "SLOT_UNAVAILABLE", f"That delivery time is not available: {why}.",
                details={"restaurant_id": r.id, "open_hours": r.open_hours},
                next_step="Pick another slot from the list, or order for now."))
        low = max(1, math.ceil((slot - utcnow()).total_seconds() / 60))  # minutes until the slot
        high = low + 15
        eta_text = f"arrives about {slot.astimezone(schedule.IST).strftime('%H:%M')} ({schedule.slot_label(slot, utcnow())})"
    sc = spend_check(ctx, bill.total)
    ttl = ctx.settings.confirmation_ttl_minutes
    conf = Confirmation(
        id="cnf_" + secrets.token_urlsafe(18), user_id=ctx.user.id, restaurant_id=r.id,
        cart_hash=cart_hash(cart), total=bill.total, bill=bill.model_dump(), incognito=p.incognito,
        expires_at=utcnow() + timedelta(minutes=ttl),
        delivery_instructions=list(dict.fromkeys(p.delivery_instructions)), contactless=p.contactless,
        gate_note=checked_note(p.gate_note), scheduled_for=slot,
    )
    ctx.db.add(conf)
    ev = audit.record(ctx, "preview_order", args, confirmation_id=conf.id,
                      details={"total": bill.total, "needs_high_value_ack": sc.needs_reconfirmation})
    ev.private = p.incognito
    ctx.db.commit()
    ack = (" This order needs the user's explicit re-confirmation because: " + "; ".join(sc.reasons)
           + ". If they confirm, call place_order with acknowledge_high_value=true.") if sc.needs_reconfirmation else ""
    return PreviewView(
        confirmation_id=conf.id, expires_at=conf.expires_at.isoformat(), expires_in_seconds=ttl * 60,
        restaurant_id=r.id, restaurant_name=r.name, items=bill.lines, bill=bill,
        eta=EtaRange(low_min=low, high_min=high, label=eta_text),
        delivery_address=ctx.user.address, incognito=p.incognito,
        needs_high_value_ack=sc.needs_reconfirmation, high_value_reasons=sc.reasons,
        warnings=[f"Delivering to your saved address: {ctx.user.address}"],
        next_step="Show the user these items, the total and the address, and wait for an explicit yes. "
                  "Then call place_order with this confirmation_id. Do not place the order without a yes." + ack,
        injection_flagged=injection.scan(r.description).flagged,
        scheduled_for=_iso(slot), scheduled_label=schedule.slot_label(slot, utcnow()) if slot else None,
    )


# ---------- place ----------

def _allergy_card(ctx: Ctx, order_id: str, cart: Cart) -> dict:
    u = ctx.user
    profiles = profiles_for(ctx)
    items = []
    for it in cart.items:
        v = verdict(profiles, it.dish)
        items.append({"name": it.dish.name, "quantity": it.quantity, "allergens_listed": v.declared,
                      "may_contain_from_name": v.inferred})
    avoid = sorted(u.allergens or [])
    note = f"Customer diet: {_DIET_TEXT[u.diet]}."
    if avoid:
        note += (f" Allergy: {', '.join(avoid)}. Please keep these out of every item and use clean "
                 "utensils and surfaces.")
    else:
        note += " No declared allergies."
    return AllergyCard(order_id=order_id, diet=u.diet, avoid=avoid, items=items, kitchen_note=note).model_dump()


def _window_events(ctx: Ctx, place_event_id: int) -> list[AuditEvent]:
    """Audit events that led to an order: after the user's previous successful order, up to this one."""
    prev = ctx.db.scalar(
        select(AuditEvent.id).where(AuditEvent.user_id == ctx.user.id, AuditEvent.tool == "place_order",
                                    AuditEvent.outcome == "ok", AuditEvent.id < place_event_id,
                                    AuditEvent.order_id.is_not(None))
        .order_by(AuditEvent.id.desc()).limit(1))
    q = select(AuditEvent).where(AuditEvent.user_id == ctx.user.id, AuditEvent.id <= place_event_id,
                                 AuditEvent.tool.not_in(["eval_token_created", "signup", "login"]))
    if prev is not None:
        q = q.where(AuditEvent.id > prev)
    return list(ctx.db.scalars(q.order_by(AuditEvent.id)))


def check_before_order(ctx: Ctx, conf: Confirmation, data: PlaceOrderIn, tool: str, args: dict):
    """Every check between a confirmation and an order: expiry, the cart still matching the preview (price promise,
    hash, final total) and the high-value re-confirmation. place_order runs it; so does an online payment BEFORE
    any money is taken, so a payment can never be for an order that would be refused."""
    cid = conf.id
    now = utcnow()
    if now >= conf.expires_at:
        _fail(ctx, tool, args, Refusal(
            "CONFIRMATION_EXPIRED", "This confirmation has expired (they last 10 minutes) or was invalidated.",
            next_step="Call preview_order again and ask the user to confirm the new preview."), confirmation_id=cid)

    cart = _cart(ctx)
    if cart is None or not cart.items:
        _fail(ctx, tool, args, Refusal("CART_CHANGED", "Your cart is empty now, so it no longer matches the preview.",
                                       next_step="Rebuild the cart and preview again."), confirmation_id=cid)

    # Price promise: every unit price must still be what the user saw.
    promised = {line["dish_id"]: line["unit_price"] for line in conf.bill.get("lines", [])}
    changed = [{"dish_id": it.dish_id, "name": it.dish.name, "previewed": promised[it.dish_id], "now": it.dish.price}
               for it in cart.items if it.dish_id in promised and promised[it.dish_id] != it.dish.price]
    if changed:
        conf.expires_at = now  # invalidate: the user must see and approve the new prices
        _fail(ctx, tool, args, Refusal(
            "PRICE_CHANGED", "Prices changed since the preview: " + ", ".join(
                f"{c['name']} Rs {c['previewed']} -> Rs {c['now']}" for c in changed) + ".",
            details={"changed": changed}, next_step="Call preview_order again and ask the user to confirm the new total."),
            confirmation_id=cid)

    if cart_hash(cart) != conf.cart_hash:
        conf.expires_at = now
        _fail(ctx, tool, args, Refusal(
            "CART_CHANGED", "The cart changed after the preview, so this confirmation no longer matches it.",
            next_step="Call preview_order again and ask the user to confirm the new preview."), confirmation_id=cid)

    r, km, bill = _validate_cart(ctx, cart, tool, args, conf_id=cid)
    if bill.total != conf.total:  # e.g. the address (and so the delivery fee) changed
        conf.expires_at = now
        _fail(ctx, tool, args, Refusal(
            "PRICE_CHANGED", f"The total changed since the preview (Rs {conf.total} -> Rs {bill.total}).",
            details={"previewed_total": conf.total, "total_now": bill.total},
            next_step="Call preview_order again and ask the user to confirm."), confirmation_id=cid)

    sc = spend_check(ctx, bill.total)
    if sc.needs_reconfirmation and not data.acknowledge_high_value:
        _fail(ctx, tool, args, Refusal(
            "ASK_USER_AGAIN", "This order needs the user's explicit re-confirmation: " + "; ".join(sc.reasons) + ".",
            details={"reason": "high_value", "reasons": sc.reasons, "total": bill.total,
                     "confirmation_id_still_valid": True},
            next_step="Tell the user the total and why it needs a second yes. Only if they clearly agree, call "
                      "place_order again with the same confirmation_id and acknowledge_high_value=true."),
              confirmation_id=cid)
    return cart, r, km, bill, sc


def own_confirmation(ctx: Ctx, cid: str, tool: str, args: dict) -> Confirmation:
    conf = ctx.db.get(Confirmation, cid)
    if conf is None or conf.user_id != ctx.user.id:  # another user's id looks exactly like a missing one
        _fail(ctx, tool, args, Refusal(
            "CONFIRMATION_INVALID", "No valid confirmation with this id. Orders need a confirmation id from "
            "preview_order.", next_step="Call preview_order, show the preview to the user and wait for an explicit "
            "yes, then call place_order with the new confirmation_id."), confirmation_id=cid)
    return conf


def place_order(ctx: Ctx, data: PlaceOrderIn) -> OrderOut:
    args = data.model_dump()
    tool = "place_order"
    cid = data.confirmation_id.strip()
    conf = own_confirmation(ctx, cid, tool, args)

    if conf.used_at is not None:  # idempotent: the same confirmation never creates a second order
        order = ctx.db.get(Order, conf.order_id)
        ev = audit.record(ctx, tool, args, confirmation_id=cid, details={"idempotent_replay": True})
        ev.order_id, ev.private = order.id, order.incognito
        ctx.db.commit()
        out = order_out(ctx, order)
        out.idempotent_replay = True
        return out

    cart, r, km, bill, sc = check_before_order(ctx, conf, data, tool, args)
    now = utcnow()
    order_id = "TW-" + secrets.token_hex(4).upper()
    otp_salt, otp_hash = delivery.new_otp(ctx.settings, order_id)
    prep = max(it.dish.prep_minutes for it in cart.items)
    low, high = eta_range(prep, km, ctx.raining)
    # kitchen requests travel with the order (they are inside the cart hash the confirmation was bound to)
    opts = {it.dish_id: (it.spice_pref, it.cooking_note) for it in cart.items}
    order = Order(
        id=order_id, user_id=ctx.user.id, restaurant_id=r.id, confirmation_id=cid,
        subtotal=bill.subtotal, delivery_fee=bill.delivery_fee, gst_food=bill.gst_food,
        gst_delivery=bill.gst_delivery, total=bill.total,
        delivery_address=ctx.user.address, delivery_lat=ctx.user.lat, delivery_lng=ctx.user.lng,  # profile only
        contact_phone=ctx.user.phone,  # also from the profile only, like the address
        eta_low_min=low, eta_high_min=high, prep_minutes=prep, distance_km=round(km, 3), rain=ctx.raining,
        incognito=conf.incognito, allergy_card=_allergy_card(ctx, order_id, cart), placed_at=now,
        rider_id=delivery.assign_rider(order_id), otp_salt=otp_salt, otp_hash=otp_hash,
        delivery_instructions=conf.delivery_instructions or [], contactless=bool(conf.contactless),
        gate_note=conf.gate_note, scheduled_for=conf.scheduled_for,
        items=[OrderItem(user_id=ctx.user.id, dish_id=line.dish_id, name=line.name, unit_price=line.unit_price,
                         quantity=line.quantity, line_total=line.line_total,
                         spice_pref=opts.get(line.dish_id, (None, None))[0],
                         cooking_note=opts.get(line.dish_id, (None, None))[1]) for line in bill.lines],
    )
    ctx.db.add(order)
    conf.used_at, conf.order_id = now, order_id
    cart.items.clear()
    cart.restaurant_id, cart.restaurant = None, None
    cart.version += 1
    try:
        ctx.db.flush()
    except IntegrityError:  # a concurrent place_order with the same confirmation won the race
        ctx.db.rollback()
        existing = ctx.db.scalar(select(Order).where(Order.confirmation_id == cid))
        out = order_out(ctx, existing)
        out.idempotent_replay = True
        return out
    ev = audit.record(ctx, tool, args, confirmation_id=cid,
                      details={"total": bill.total, "acknowledged_high_value": data.acknowledge_high_value,
                               "spend_reasons": sc.reasons})
    ev.order_id, ev.private = order_id, conf.incognito
    ctx.db.flush()
    if conf.incognito:  # hide the whole trail that led here from history and agent memory
        ids = [e.id for e in _window_events(ctx, ev.id)]
        ctx.db.execute(update(AuditEvent).where(AuditEvent.id.in_(ids)).values(private=True))
    ctx.db.commit()
    from .payments import close_pending  # lazy: payments imports this module
    close_pending(ctx, cid)
    _notify_placed(ctx, order, r.name, cid)
    return order_out(ctx, order)


def _notify_placed(ctx: Ctx, order: Order, restaurant: str, cid: str) -> None:
    """Essential notifications after the order is committed; a failure here never undoes the order."""
    from . import notify
    try:
        notify.notify(ctx.db, ctx.settings, ctx.user, "order_placed", dedupe_key=f"{order.id}:PLACED:order_placed",
                      order_id=order.id, restaurant=restaurant,
                      total=order.total)
        if ctx.actor in ("mcp", "genie"):  # an assistant acted: the user always gets a receipt
            client = "Genie" if ctx.actor == "genie" else "Your MCP client"
            notify.notify(ctx.db, ctx.settings, ctx.user, "ai_action_receipt", client=client, tool="place_order",
                          time=datetime.now(notify.IST).strftime("%H:%M"), confirmation_id=cid)
        order.notified_status = "PLACED"
        ctx.db.commit()
    except Exception as e:  # noqa: BLE001
        ctx.db.rollback()
        log.warning("order notification failed: %s", type(e).__name__)


# ---------- status simulator ----------

@dataclass
class Sim:
    status: str          # public lifecycle status
    stage: str           # Addendum 9 sub-stage
    elapsed: float       # simulated minutes since placing
    ms: dict[str, float]  # public status -> simulated minute it starts
    stages: dict[str, float]  # sub-stage -> simulated minute it starts
    start: datetime      # when the clock starts: placed_at, or for a scheduled order the time that lands it at the slot
    waiting: bool = False  # a scheduled order before its kitchen start


def simulate(order: Order, now: datetime, speed: float) -> Sim:
    """Status is computed on read from placed_at: no background job, nothing to get stuck."""
    full = delivery.milestones(order.prep_minutes, travel_minutes(order.distance_km, bool(order.rain)), delivery.AUTO_HANDOVER_MIN,
                               bool(order.contactless))
    start = order.placed_at
    if order.scheduled_for is not None:  # schedule for later: the kitchen starts so the rider reaches the door at the slot
        start = max(order.placed_at, order.scheduled_for - timedelta(minutes=full["AT_DOOR"] / speed))
    handed = order.handed_over_at is not None and order.handed_over_at <= now
    if order.handed_over_at is not None:
        full["DELIVERED"] = (order.handed_over_at - start).total_seconds() / 60.0 * speed
    end = order.cancelled_at if order.cancelled_at else now
    waiting = end < start
    elapsed = max(0.0, (end - start).total_seconds() / 60.0 * speed)
    ms = {"PLACED": 0.0, "ACCEPTED": full["ACCEPTED"], "PREPARING": full["PREPARING"],
          "OUT_FOR_DELIVERY": full["PICKED_UP"], "DELIVERED": full["DELIVERED"]}
    if order.cancelled_at:
        return Sim("CANCELLED", "CANCELLED", elapsed, ms, full, start, waiting)
    stage = delivery.stage_at(full, elapsed, handed)
    return Sim(delivery.PUBLIC_OF_STAGE[stage], stage, elapsed, ms, full, start, waiting)


def compute_status(order: Order, now: datetime, speed: float) -> tuple[str, float, dict[str, float]]:
    sim = simulate(order, now, speed)
    return sim.status, sim.elapsed, sim.ms


def order_bill(order: Order) -> Bill:
    return Bill(
        lines=[BillLine(dish_id=i.dish_id, name=i.name, unit_price=i.unit_price, quantity=i.quantity,
                        line_total=i.line_total) for i in order.items],
        subtotal=order.subtotal, delivery_fee=order.delivery_fee, delivery_fee_rule=DELIVERY_FEE_RULE,
        distance_km=round(order.distance_km, 2), gst_food=order.gst_food, gst_delivery=order.gst_delivery,
        gst_total=order.gst_food + order.gst_delivery, total=order.total, not_charged=NOT_CHARGED,
        note="Food + one delivery fee + GST. No platform, packaging, rain, surge or small cart fees.",
    )


def order_out(ctx: Ctx, order: Order, now: datetime | None = None) -> OrderOut:
    now = now or utcnow()
    speed = max(ctx.settings.order_sim_speed, 0.001)
    sim = simulate(order, now, speed)
    status, elapsed, ms = sim.status, sim.elapsed, sim.ms
    r = ctx.db.get(Restaurant, order.restaurant_id)
    def reached(st: str) -> bool:  # DELIVERED needs the handover, not just the clock
        return sim.stage == "DELIVERED" if st == "DELIVERED" else elapsed >= ms[st]

    timeline = [TimelineStep(status=st, at=((order.placed_at if st == "PLACED" else sim.start)
                                            + timedelta(minutes=ms[st] / speed)).isoformat(),
                             done=reached(st)) for st in STATUSES]
    if order.cancelled_at:
        timeline.append(TimelineStep(status="CANCELLED", at=order.cancelled_at.isoformat(), done=True))

    route, route_source = delivery.route_for(r.id, (r.lat, r.lng), (order.delivery_lat, order.delivery_lng))
    full = sim.stages
    rider = None
    if sim.stage in ("PICKED_UP", "ARRIVING", "AT_DOOR", "DELIVERED"):
        span = full["AT_DOOR"] - full["PICKED_UP"]
        progress = 1.0 if sim.stage in ("AT_DOOR", "DELIVERED") or span <= 0 else \
            min(1.0, (elapsed - full["PICKED_UP"]) / span)
        lat, lng = delivery.point_along(route, progress)
        rider = RiderPosition(lat=lat, lng=lng, progress=round(progress, 3))
    elif sim.stage in ("ACCEPTED", "PREPARING", "RIDER_ASSIGNED", "AT_RESTAURANT"):
        rider = RiderPosition(lat=r.lat, lng=r.lng, progress=0.0)

    eta = None
    if sim.stage not in ("AT_DOOR", "DELIVERED", "CANCELLED"):
        # Owner audit P0.5: the minutes the remaining stages need (rest of the cooking, pickup, the ride), in the
        # order's own minutes, so ORDER_SIM_SPEED (a faster clock for local checks) never turns "preparing" into
        # "1 to 2 min". The low end is never below what the stages need; the high end adds the usual 15 %.
        remaining = max(0.0, full["AT_DOOR"] - elapsed)
        low = max(1, math.ceil(remaining))
        high = max(low + 2, math.ceil(remaining * 1.15))
        eta = EtaRange(low_min=low, high_min=high, label=eta_label(low, high))
        if sim.waiting and order.scheduled_for is not None:  # scheduled, kitchen not started: count to the slot
            low = max(1, math.ceil((order.scheduled_for - now).total_seconds() / 60))
            eta = EtaRange(low_min=low, high_min=low + 15, label="arrives about "
                           + order.scheduled_for.astimezone(schedule.IST).strftime("%H:%M"))

    delivered_at = on_time = reason = None
    method = order.handover_method
    if sim.stage == "DELIVERED":
        delivered_min = full["DELIVERED"]
        delivered_at = (sim.start + timedelta(minutes=delivered_min / speed)).isoformat()
        method = method or ("contactless" if order.contactless else "otp_simulated")
        late_by = delivered_min - order.eta_high_min
        on_time = late_by <= 0
        reason = delivery.delay_reason(late_by, delivered_min - full["AT_DOOR"], method)
    # The handover code is for the customer's own eyes: never for assistant tokens (MCP clients, Genie).
    show_otp = (not order.contactless and sim.stage not in ("DELIVERED", "CANCELLED")
                and ctx.token_kind in ("session", "eval"))  # the owner in the web app; never genie or MCP
    detail = DeliveryDetailView(
        stage=sim.stage, stage_label=(f"Scheduled for {schedule.slot_label(order.scheduled_for, now)}: the kitchen "
                                      "starts in time" if sim.waiting and order.scheduled_for
                                      else delivery.STAGE_LABELS[sim.stage]),
        rider=delivery.rider_card(order.rider_id) if elapsed >= full["RIDER_ASSIGNED"] or
        sim.stage == "DELIVERED" else None,
        otp=delivery.otp_for_owner(ctx.settings, order) if show_otp else None,
        instructions=[delivery.INSTRUCTIONS[i] for i in (order.delivery_instructions or []) if i in delivery.INSTRUCTIONS],
        gate_note=order.gate_note,
        contactless=bool(order.contactless), handover_method=method if sim.stage == "DELIVERED" else None,
        delivered_at=delivered_at, on_time=on_time, delay_reason=reason, route_source=route_source,
        route_label=delivery.ROUTE_LABELS[route_source],
        route=[[round(a, 5), round(b, 5)] for a, b in route],
        rating={"food": order.food_rating, "rider": order.rider_rating, "packaging": order.packaging_rating,
                "comment": order.rating_comment} if order.food_rating else None,
        tip_amount=order.tip_amount or 0,
    )

    if order.user_id == ctx.user.id and order.notified_status != status and status != "CANCELLED":
        from . import notify  # status is computed on read, and so are its notifications (once per status)
        try:
            notify.catch_up(ctx.db, ctx.settings, ctx.user, order, status, eta.label if eta else None)
            ctx.db.commit()
        except Exception as e:  # noqa: BLE001 - a notification never breaks reading an order
            ctx.db.rollback()
            log.warning("status notification failed: %s", type(e).__name__)

    return OrderView(
        order_id=order.id, status=status, restaurant_id=r.id, restaurant_name=r.name,
        items=order_bill(order).lines, bill=order_bill(order), delivery_address=order.delivery_address,
        contact_phone=order.contact_phone,
        placed_at=order.placed_at.isoformat(), eta=eta, timeline=timeline, rider=rider,
        restaurant_location={"lat": r.lat, "lng": r.lng}, home_location={"lat": order.delivery_lat,
                                                                       "lng": order.delivery_lng},
        incognito=order.incognito, can_cancel=status in CANCELLABLE, cancelled_at=_iso(order.cancelled_at),
        refund_status=order.refund_status, refund_amount=order.refund_amount, confirmation_id=order.confirmation_id,
        delivery=detail, injection_flagged=injection.scan(r.description).flagged,
        **_payment_fields(ctx, order),
        item_notes=[ItemNote(dish_id=i.dish_id, name=i.name, spice_pref=i.spice_pref, cooking_note=i.cooking_note)
                    for i in order.items if i.spice_pref or i.cooking_note],
        scheduled_for=_iso(order.scheduled_for),
        feedback_triage=_feedback_triage(ctx, order),
    )


def _feedback_triage(ctx: Ctx, order: Order) -> list[TriageOut]:
    """Problem reports and a low-rating (or allergy) comment, sorted: allergy concerns first. Web only."""
    rows = []
    issues = ctx.db.scalars(select(OrderIssue).where(OrderIssue.order_id == order.id).order_by(OrderIssue.id)).all()
    for i in issues:
        tr = triage.triage(order, i.note, i.type)
        rows.append(TriageOut(source="report", text=i.note, category=tr.category, label=tr.label, priority=tr.priority,
                              signals=tr.signals, owed_inr=tr.refund_inr, rule=tr.rule, at=i.created_at.isoformat()))
    rt = triage.rating_triage(order)
    if rt is not None:
        rows.append(TriageOut(source="rating", text=order.rating_comment or "", category=rt.category, label=rt.label,
                              priority=rt.priority, signals=rt.signals, owed_inr=rt.refund_inr, rule=rt.rule))
    return sorted(rows, key=lambda t: t.priority)




def _payment_fields(ctx: Ctx, order: Order) -> dict:
    """How this order is paid, in fields the order page can show as they are (no raw event names)."""
    method = order.payment_method or "pay_on_delivery"
    p = ctx.db.get(Payment, order.payment_id) if order.payment_id else None
    note = None
    if method != "online":
        started = ctx.db.scalar(select(Payment).where(
            Payment.user_id == order.user_id, Payment.status == "abandoned",
            Payment.failure_reason.contains(order.confirmation_id)))  # set by payments.close_pending
        if started is not None:
            note = "An online payment was started but not completed, so nothing was charged online. Pay on delivery."
    return {"payment_method": method, "payment_status": p.status if p else None,
            "payment_reference": p.rzp_payment_id if p and p.status in ("paid", "refunded") else None,
            "payment_note": note}


def _own_order(ctx: Ctx, order_id: str, tool: str, args: dict) -> Order:
    order = ctx.db.get(Order, (order_id or "").strip().upper())
    if order is None or order.user_id != ctx.user.id:
        _fail(ctx, tool, args, NotFound("ORDER_NOT_FOUND", f"No order {order_id} on your account."), outcome="error")
    return order


def track_order(ctx: Ctx, order_id: str) -> OrderOut:
    args = {"order_id": order_id}
    order = _own_order(ctx, order_id, "track_order", args)
    out = order_out(ctx, order)
    ev = audit.record(ctx, "track_order", args, details={"status": out.status})
    ev.order_id, ev.private = order.id, order.incognito
    ctx.db.commit()
    return out


def cancel_order(ctx: Ctx, order_id: str, reason: str = "") -> CancelOut:
    args = {"order_id": order_id, "reason": reason}
    order = _own_order(ctx, order_id, "cancel_order", args)
    status, _, _ = compute_status(order, utcnow(), max(ctx.settings.order_sim_speed, 0.001))
    if status == "CANCELLED":  # idempotent
        return CancelOut(order_id=order.id, status="CANCELLED", refund_status=order.refund_status,
                         refund_amount=order.refund_amount, message="This order was already cancelled.")
    if status not in CANCELLABLE:
        _fail(ctx, "cancel_order", args, Refusal(
            "CANCEL_NOT_ALLOWED", f"This order is {status.replace('_', ' ').lower()}; it can only be cancelled "
            "before it leaves the restaurant.", details={"status": status},
            next_step="Offer report_issue instead if something is wrong."), order_id=order.id, private=order.incognito)
    order.cancelled_at = utcnow()
    order.cancel_reason = reason[:200] or None
    order.refund_amount = order.total
    from . import payments  # here, not at the top: payments imports this module
    online = payments.refund_for_cancel(ctx, order)  # paid online: full refund to the source (test mode)
    order.refund_status = online or "REFUND_INITIATED"
    ev = audit.record(ctx, "cancel_order", args, details={"refund_amount": order.total, "status_was": status,
                                                          "refund_status": order.refund_status})
    ev.order_id, ev.private = order.id, order.incognito
    ctx.db.commit()
    from . import notify
    try:
        notify.notify(ctx.db, ctx.settings, ctx.user, "order_cancelled", dedupe_key=f"{order.id}:CANCELLED:order_cancelled",
                      order_id=order.id, refund=order.total)
        ctx.db.commit()
    except Exception:  # noqa: BLE001 - the cancel stands whatever happens to the notification
        ctx.db.rollback()
    msg = (f"Cancelled. Full refund of Rs {order.total} to your original payment method."
           if online == "REFUNDED_TO_SOURCE" else
           f"Cancelled. Refund of Rs {order.total} is pending with the payment provider." if online else
           f"Cancelled. Full refund of Rs {order.total} initiated (pay on delivery: nothing was charged).")
    return CancelOut(order_id=order.id, status="CANCELLED", refund_status=order.refund_status,
                     refund_amount=order.total, message=msg)


def list_orders(ctx: Ctx, include_incognito: bool = False) -> list[OrderOut]:
    q = select(Order).where(Order.user_id == ctx.user.id)
    if not include_incognito:
        q = q.where(Order.incognito.is_(False))  # incognito orders never appear in history
    return [order_out(ctx, o) for o in ctx.db.scalars(q.order_by(Order.placed_at.desc()))]


def order_history(ctx: Ctx, limit: int = 10, when: str | None = None) -> OrderHistoryOut:
    """For 'my usual' and 'same as last Friday'. Never includes incognito orders.

    `when` ("last friday", "yesterday", an ISO date) keeps only orders placed on that IST day; the day is worked out
    here (services/days.py), so no client has to do calendar maths. "usual" then counts that day's dishes."""
    from collections import Counter

    from .cart import IST
    from .days import resolve_day

    day = None
    if when:
        day = resolve_day(when)
        if day is None:
            _fail(ctx, "order_history", {"limit": limit, "when": when},
                  InvalidInput("UNKNOWN_DAY", f"I could not tell which day '{when[:40]}' means. "
                                              "Try a weekday, 'yesterday' or a date like 2026-12-18."), outcome="error")
    if ctx.user.remember_taste is False:  # taste memory off: the same answer as having no history (same schema)
        audit.record(ctx, "order_history", {"limit": limit, **({"when": when} if when else {})},
                     details={"orders": 0, "taste_memory": "off"})
        ctx.db.commit()
        return OrderHistoryOut(orders=[], usual=[], day=day.isoformat() if day else None,
                               note="Taste memory is off in this user's profile, so past orders are not used for "
                                    "'your usual'. Ask what they would like, or they can turn it on in Profile.")
    query = select(Order).where(Order.user_id == ctx.user.id, Order.incognito.is_(False)).order_by(Order.placed_at.desc())
    if ctx.user.taste_reset_at is not None:  # "erase": memory starts again from that moment; orders are kept
        query = query.where(Order.placed_at >= ctx.user.taste_reset_at)
    rows = ctx.db.scalars(query.limit(200 if day else limit)).all()
    if day:
        rows = [o for o in rows if o.placed_at.astimezone(IST).date() == day][:limit]
    out, counts, names = [], Counter(), {}
    speed = max(ctx.settings.order_sim_speed, 0.001)
    for o in rows:
        r = ctx.db.get(Restaurant, o.restaurant_id)
        local = o.placed_at.astimezone(IST)
        out.append(HistoryOrder(order_id=o.id, placed_at=o.placed_at.isoformat(), weekday_ist=local.strftime("%A"),
                                placed_on_ist=local.date().isoformat(), restaurant_id=r.id,
                                restaurant_name=r.name, items=order_bill(o).lines, total=o.total,
                                status=compute_status(o, utcnow(), speed)[0]))
        if o.cancelled_at is None:
            for i in o.items:
                counts[i.dish_id] += i.quantity
                names[i.dish_id] = i.name
    audit.record(ctx, "order_history", {"limit": limit, **({"when": when} if when else {})},
                 details={"orders": len(out), **({"day": day.isoformat()} if day else {})})
    ctx.db.commit()
    usual = [{"dish_id": d, "name": names[d], "times": n} for d, n in counts.most_common(5)]
    if day is None:
        return OrderHistoryOut(orders=out, usual=usual)
    label = day.strftime("%A %d %b").replace(" 0", " ")
    note = (f"Orders placed on {label} (IST). Incognito orders are never included." if out else
            f"No orders on {label} (IST). Incognito orders are never included; 'my usual' looks across all days.")
    return OrderHistoryOut(orders=out, usual=usual, day=day.isoformat(), note=note)


def erase_taste(ctx: Ctx) -> dict:
    """Erase taste memory: 'your usual' forgets every order placed before now. Orders are NOT deleted (bills,
    invoices, refunds and Your orders still need them); memory simply starts again from this moment."""
    now = utcnow()
    q = select(Order.id).where(Order.user_id == ctx.user.id, Order.incognito.is_(False))
    if ctx.user.taste_reset_at is not None:
        q = q.where(Order.placed_at >= ctx.user.taste_reset_at)
    forgotten = len(ctx.db.scalars(q).all())
    ctx.user.taste_reset_at = now
    audit.record(ctx, "erase_taste", {}, details={"orders_forgotten": forgotten})
    ctx.db.commit()
    return {"taste_reset_at": now.isoformat(), "orders_forgotten": forgotten,
            "note": "Your usual now starts fresh. Past orders stay in Your orders for bills and refunds."}


def report_issue(ctx: Ctx, order_id: str, data: IssueIn) -> IssueOut:
    args = {"order_id": order_id, **data.model_dump()}
    order = _own_order(ctx, order_id, "report_issue", args)
    if order.cancelled_at:
        _fail(ctx, "report_issue", args, InvalidInput("ISSUE_NOT_ALLOWED", "This order was cancelled."),
              outcome="error", order_id=order.id, private=order.incognito)
    tr = triage.triage(order, data.note, data.type)  # words beat the ticked box; an allergy concern always wins
    issue = OrderIssue(order_id=order.id, user_id=ctx.user.id, type=data.type, note=data.note.strip(),
                       status=triage.status(tr))
    ctx.db.add(issue)
    ctx.db.flush()
    ev = audit.record(ctx, "report_issue", args, details={"issue_id": issue.id, "triage": tr.category,
                                                          "priority": tr.priority, "owed_inr": tr.refund_inr})
    ev.order_id, ev.private = order.id, order.incognito
    ctx.db.commit()
    return IssueOut(issue_id=issue.id, order_id=order.id, type=data.type, status=issue.status,
                    message=triage.message(tr))


def allergy_card(ctx: Ctx, order_id: str) -> AllergyCard:
    order = _own_order(ctx, order_id, "allergy_card", {"order_id": order_id})
    return AllergyCard(**order.allergy_card)


# ---------- order replay ----------

_STEP = {
    "search_restaurants": "Searched restaurants", "get_menu": "Opened a menu", "add_to_cart": "Added to cart",
    "update_cart_item": "Changed a quantity", "clear_cart": "Cleared the cart", "view_cart": "Viewed the cart",
    "preview_order": "Previewed the bill", "place_order": "Placed the order", "track_order": "Tracked the order",
    "cancel_order": "Cancelled the order", "report_issue": "Reported an issue",
    "injection_shield": "Ignored instructions hidden in restaurant text", "update_profile": "Updated the profile",
    "explain_bill": "Explained the bill",
}


def _step_name(e: AuditEvent) -> str:
    if e.outcome == "blocked":
        if e.tool == "place_order" and (e.blocked_reason or "").startswith("ASK_USER_AGAIN"):
            return "Asked the user to confirm again"
        if e.tool == "injection_shield":
            return _STEP["injection_shield"]
        return f"Blocked: {_STEP.get(e.tool, e.tool).lower()}"
    if e.tool == "place_order":
        return "User said yes: order placed" if not e.details.get("idempotent_replay") else "Repeated place (same order)"
    return _STEP.get(e.tool, e.tool)


def replay(ctx: Ctx, order_id: str) -> ReplayOut:
    """Rebuild the story of an order from the audit log: what was searched, what was blocked
    and why, the preview and its confirmation id, the yes, and what happened after."""
    order = _own_order(ctx, order_id, "order_replay", {"order_id": order_id})
    place_ev = ctx.db.scalar(select(AuditEvent).where(
        AuditEvent.user_id == ctx.user.id, AuditEvent.order_id == order.id, AuditEvent.tool == "place_order",
        AuditEvent.outcome == "ok").order_by(AuditEvent.id).limit(1))
    events = _window_events(ctx, place_ev.id) if place_ev else []
    after = ctx.db.scalars(select(AuditEvent).where(
        AuditEvent.user_id == ctx.user.id, AuditEvent.order_id == order.id,
        AuditEvent.id > (place_ev.id if place_ev else 0)).order_by(AuditEvent.id)).all()
    steps = []
    for e in [*events, *after]:
        summary = ", ".join(f"{k}={v}" for k, v in e.args_summary.items())
        steps.append(ReplayStep(at=e.created_at.isoformat(), step=_step_name(e), tool=e.tool, actor=e.actor,
                                outcome=e.outcome, summary=summary, blocked_reason=e.blocked_reason,
                                confirmation_id=e.confirmation_id))
    return ReplayOut(order_id=order.id, steps=steps)


# ---------- delivery actions (Addendum 9) ----------

MAX_OTP_ATTEMPTS = 5
_CHAT_REPLIES = [
    (("where", "kahan", "kidhar", "how long", "kitna time", "late"), "On my way, following the route in the app. "
     "The ETA on your screen is the honest one. (Automated reply)"),
    (("gate", "floor", "flat", "building", "landmark"), "Got it, I will follow your directions. (Automated reply)"),
    (("call", "phone"), "Calls are not available yet; I will message you here when I arrive. (Automated reply)"),
    (("thank", "shukriya", "dhanyavad"), "Thank you! Enjoy your meal. (Automated reply)"),
]


def handover(ctx: Ctx, order_id: str, otp: str) -> OrderOut:
    """The rider marks the order delivered by entering the 4 digit code the customer reads out.
    Only once the order is out for delivery; 5 wrong attempts lock the code."""
    args = {"order_id": order_id}
    order = _own_order(ctx, order_id, "handover", args)
    sim = simulate(order, utcnow(), max(ctx.settings.order_sim_speed, 0.001))
    if sim.status != "OUT_FOR_DELIVERY" or order.contactless:
        _fail(ctx, "handover", args, Refusal("HANDOVER_NOT_ALLOWED", f"Handover is only possible while the order is "
              f"out for delivery and not contactless (now: {sim.stage}).", details={"stage": sim.stage}),
              order_id=order.id, private=order.incognito)
    if order.otp_attempts >= MAX_OTP_ATTEMPTS:
        _fail(ctx, "handover", args, Refusal("OTP_LOCKED", "Too many wrong codes. Contact support from the app."),
              order_id=order.id, private=order.incognito)
    if not delivery.otp_matches(order, otp):
        order.otp_attempts += 1
        _fail(ctx, "handover", args, Refusal("OTP_INVALID", "That delivery code is not right.",
              details={"attempts_left": MAX_OTP_ATTEMPTS - order.otp_attempts}),
              order_id=order.id, private=order.incognito)
    order.handed_over_at, order.handover_method = utcnow(), "otp"
    ev = audit.record(ctx, "handover", args, details={"method": "otp"})
    ev.order_id, ev.private = order.id, order.incognito
    ctx.db.commit()
    return order_out(ctx, order)


def _delivered(ctx: Ctx, order_id: str, tool: str, args: dict) -> Order:
    order = _own_order(ctx, order_id, tool, args)
    if simulate(order, utcnow(), max(ctx.settings.order_sim_speed, 0.001)).status != "DELIVERED":
        _fail(ctx, tool, args, Refusal("NOT_DELIVERED_YET", "You can do this once the order is delivered."),
              outcome="error", order_id=order.id, private=order.incognito)
    return order


def rate(ctx: Ctx, order_id: str, data: RatingIn) -> OrderOut:
    """Separate food, rider and (optional, owner audit P2.17) packaging ratings, after delivery."""
    args = {"order_id": order_id, "food": data.food, "rider": data.rider, "packaging": data.packaging}
    order = _delivered(ctx, order_id, "rate_order", args)
    order.food_rating, order.rider_rating = data.food, data.rider
    order.packaging_rating = data.packaging
    order.rating_comment = data.comment.strip() or None
    ev = audit.record(ctx, "rate_order", args)
    ev.order_id, ev.private = order.id, order.incognito
    ctx.db.commit()
    return order_out(ctx, order)


def tip(ctx: Ctx, order_id: str, data: TipIn) -> OrderOut:
    """Optional post-delivery tip, recorded as a separate line; 100% goes to the rider (recorded only, no payment is taken)."""
    args = {"order_id": order_id, "amount": data.amount}
    order = _delivered(ctx, order_id, "tip_rider", args)
    order.tip_amount = (order.tip_amount or 0) + data.amount
    ev = audit.record(ctx, "tip_rider", args)
    ev.order_id, ev.private = order.id, order.incognito
    ctx.db.commit()
    return order_out(ctx, order)


def rider_chat(ctx: Ctx, order_id: str, data: ChatIn) -> dict:
    """In-app chat with automated replies (the riders are fictional); contact details stay masked."""
    order = _own_order(ctx, order_id, "rider_chat", {"order_id": order_id})
    text = data.message.lower()
    reply = next((r for keys, r in _CHAT_REPLIES if any(k in text for k in keys)),
                 "Noted, thank you. (Automated reply)")
    rider = delivery.rider_card(order.rider_id)
    return {"order_id": order.id, "rider": rider["name"] if rider else None, "reply": reply, "automated": True}


def reorder_order(ctx: Ctx, order_id: str) -> ReorderView:
    """Refill the cart from a past order; every dish is re-checked (safety for today's profile, open, delivers),
    unsafe or unavailable ones are skipped, and price changes since then are listed (owner audit P2.18)."""
    from .cart import add_to_cart, build_cart_out, clear_cart

    order = _own_order(ctx, order_id, "reorder", {"order_id": order_id})
    clear_cart(ctx)
    added, skipped = [], []
    for it in order.items:
        try:
            add_to_cart(ctx, AddToCartIn(dish_id=it.dish_id, quantity=it.quantity))
            added.append(it.dish_id)
        except ServiceError as err:
            skipped.append({"dish_id": it.dish_id, "code": err.code, "reason": err.message})
    cart_now = build_cart_out(ctx, _cart(ctx))
    now_price = {i.dish_id: i.unit_price for i in cart_now.items}
    changes = [PriceChange(dish_id=it.dish_id, name=it.name, was=it.unit_price, now=now_price[it.dish_id])
               for it in order.items if it.dish_id in now_price and now_price[it.dish_id] != it.unit_price]
    audit.record(ctx, "reorder", {"order_id": order.id}, details={"added": added, "skipped": skipped,
                                                                 "price_changes": len(changes)})
    ctx.db.commit()
    return ReorderView(cart=cart_now, added=added, skipped=skipped, price_changes=changes, old_total=order.total,
                       new_total=cart_now.bill.total if cart_now.bill else None)

"""Cart: add_to_cart (with guardrails), view_cart, update, clear, and the spend check.

Guardrails on add, in priority order, all enforced here (not in a prompt):
1. the dish exists;
2. food safety: diet and allergens (listed + "may contain (from dish name)") for the user;
3. the restaurant is open (is_open is the only switch; open_hours is display only);
4. the restaurant delivers to the user: same city, within the delivery radius;
5. one restaurant per cart: a different restaurant needs replace_cart=true.
A refusal is written to the audit log and returned as a structured error with up to
3 safe alternatives, so the agent can offer something instead of just saying no.

view_cart re-checks every item against the CURRENT profile, so changing your allergens
after adding a dish cannot sneak it through to an order.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, time, timedelta, timezone
from typing import NoReturn

from sqlalchemy import func, select

from ..models import Cart, CartItem, Dish, Order
from ..schemas import AddToCartIn, CartItemDetail, CartItemOptionsIn, CartOut, CartView, EtaRange, SafetyReason, SpendCheck
from . import audit
from .billing import HIGH_VALUE_THRESHOLD, compute_bill, make_line
from . import injection
from .catalog import deliverability, distance_km, profiles_for, safe_alternatives, verdict
from .context import Ctx
from .errors import InvalidInput, NotFound, Refusal, ServiceError
from .geo import eta_label, eta_range
from .notes import checked_note

MAX_QTY = 20
IST = timezone(timedelta(hours=5, minutes=30))


def _cart(ctx: Ctx, create: bool = False) -> Cart | None:
    cart = ctx.db.scalar(select(Cart).where(Cart.user_id == ctx.user.id))  # ownership filter
    if cart is None and create:
        cart = Cart(user_id=ctx.user.id, version=0)
        ctx.db.add(cart)
        ctx.db.flush()
    return cart


def cart_hash(cart: Cart) -> str | None:
    """Fingerprint of exactly what would be ordered. preview_order binds a confirmation id to
    it; if anything changes (item, quantity, price, restaurant), the hash changes and the
    old confirmation stops working."""
    if not cart.items:
        return None
    snapshot = {
        "user_id": cart.user_id,
        "restaurant_id": cart.restaurant_id,
        # kitchen requests count as "what would be ordered" too, but only when set, so a cart without them hashes
        # exactly as before (owner audit P2.15)
        "items": sorted([i.dish_id, i.quantity, i.dish.price, *([i.spice_pref, i.cooking_note]
                         if (i.spice_pref or i.cooking_note) else [])] for i in cart.items),
    }
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()


def spent_today(ctx: Ctx) -> int:
    """Sum of today's (IST) non-cancelled orders for this user."""
    start_ist = datetime.combine(datetime.now(IST).date(), time.min, tzinfo=IST)
    total = ctx.db.scalar(
        select(func.coalesce(func.sum(Order.total), 0)).where(
            Order.user_id == ctx.user.id, Order.cancelled_at.is_(None),
            Order.placed_at >= start_ist.astimezone(timezone.utc)))
    return int(total or 0)


def spend_check(ctx: Ctx, total: int) -> SpendCheck:
    u = ctx.user
    already = spent_today(ctx)
    reasons = []
    if total > HIGH_VALUE_THRESHOLD:
        reasons.append(f"final total Rs {total} is above Rs {HIGH_VALUE_THRESHOLD}")
    if total > u.default_budget:
        reasons.append(f"final total Rs {total} is above your budget of Rs {u.default_budget}")
    if already + total > u.daily_spend_cap:
        reasons.append(f"today's spend would be Rs {already + total}, above your daily cap of Rs {u.daily_spend_cap}")
    return SpendCheck(needs_reconfirmation=bool(reasons), reasons=reasons,
                      high_value_threshold=HIGH_VALUE_THRESHOLD, profile_budget=u.default_budget,
                      daily_spend_cap=u.daily_spend_cap, spent_today=already)


def build_cart_out(ctx: Ctx, cart: Cart | None) -> CartOut:
    address = ctx.user.address
    if cart is None or not cart.items:
        return CartView(restaurant_id=None, restaurant_name=None, restaurant_open=None, items=[], item_count=0,
                       bill=None, eta=None, cart_hash=None, version=cart.version if cart else 0,
                       spend_check=None, warnings=[], delivery_address=address)
    r = cart.restaurant
    profiles = profiles_for(ctx)
    km = distance_km(ctx, r)
    items, lines, warnings = [], [], []
    for it in cart.items:
        d = it.dish
        v = verdict(profiles, d)
        items.append(CartItemDetail(dish_id=d.id, name=d.name, unit_price=d.price, quantity=it.quantity,
                                  line_total=d.price * it.quantity, veg_type=d.veg_type, spice_level=d.spice_level,
                                  still_safe=v.safe, unsafe_reasons=[SafetyReason(**x) for x in v.reasons],
                                  spice_pref=it.spice_pref, cooking_note=it.cooking_note))
        lines.append(make_line(d.id, d.name, d.price, it.quantity))
        if not v.safe:
            warnings.append(f"{d.name} is no longer safe for your profile: remove it before ordering.")
    if not r.is_open:
        warnings.append(f"{r.name} is closed now; this cart cannot be ordered.")
    ok, why_not = deliverability(ctx, r, km)
    if not ok:  # e.g. the user moved city after adding
        warnings.append(f"{r.name} cannot deliver to you now ({why_not}).")
    bill = compute_bill(lines, km)
    low, high = eta_range(max(it.dish.prep_minutes for it in cart.items), km, ctx.raining)
    return CartView(
        restaurant_id=r.id, restaurant_name=r.name, restaurant_open=r.is_open, items=items,
        item_count=sum(i.quantity for i in items), bill=bill,
        eta=EtaRange(low_min=low, high_min=high, label=eta_label(low, high)),
        cart_hash=cart_hash(cart), version=cart.version, spend_check=spend_check(ctx, bill.total),
        warnings=warnings, delivery_address=address, injection_flagged=injection.scan(r.description).flagged,
    )


def _refuse(ctx: Ctx, tool: str, args: dict, err: ServiceError, outcome: str = "blocked") -> NoReturn:
    """Write the blocked attempt to the audit log (committed), then raise the structured error."""
    audit.record(ctx, tool, args, outcome=outcome, blocked_reason=f"{err.code}: {err.message}",
                 details={"alternatives": [a["dish_id"] for a in err.alternatives]}, commit=True)
    raise err


def add_to_cart(ctx: Ctx, data: AddToCartIn) -> CartOut:
    # the audit keeps whether a note was given, not its text (it is free text from a person)
    args = data.model_dump(exclude_none=True, exclude={"cooking_note"}) | ({"has_note": True} if data.cooking_note else {})
    dish = ctx.db.get(Dish, data.dish_id)
    if dish is None:
        _refuse(ctx, "add_to_cart", args, NotFound(
            "DISH_NOT_FOUND", f"No dish with id {data.dish_id}.",
            next_step="Call get_menu for a restaurant to see valid dish ids."), outcome="error")
    r = dish.restaurant
    profiles = profiles_for(ctx)
    v = verdict(profiles, dish)

    if not v.safe:
        code = "ALLERGEN_CONFLICT" if any(x["code"].startswith("allergen") for x in v.reasons) else "DIET_CONFLICT"
        alts = safe_alternatives(ctx, profiles, near=dish)
        _refuse(ctx, "add_to_cart", args, Refusal(
            code, f"Not added: {dish.name} is not safe for you. " + "; ".join(x["message"] for x in v.reasons) + ".",
            details={"dish_id": dish.id, "reasons": v.reasons, "allergens_listed": v.declared,
                     "may_contain_from_name": v.inferred},
            alternatives=[a.model_dump() for a in alts],
            next_step="Tell the user why, and offer one of the safe alternatives. Never add this dish."))

    if not r.is_open:
        alts = safe_alternatives(ctx, profiles, near=dish)
        _refuse(ctx, "add_to_cart", args, Refusal(
            "RESTAURANT_CLOSED", f"Not added: {r.name} is closed and cannot take orders.",
            details={"restaurant_id": r.id, "open_hours": r.open_hours},
            alternatives=[a.model_dump() for a in alts],
            next_step="Offer a similar dish from an open restaurant."))

    ok, why_not = deliverability(ctx, r)
    if not ok:
        alts = safe_alternatives(ctx, profiles, near=dish)
        _refuse(ctx, "add_to_cart", args, Refusal(
            "OUTSIDE_DELIVERY_AREA", f"Not added: {r.name} does not deliver to your address. {why_not}.",
            details={"restaurant_id": r.id, "restaurant_city": r.city, "your_city": ctx.user.city,
                     "radius_km": ctx.settings.delivery_radius_km, "reason": "outside_delivery_area"},
            alternatives=[a.model_dump() for a in alts],
            next_step="Offer one of the safe alternatives from the user's own city."))

    try:
        note = checked_note(data.cooking_note)
    except ServiceError as err:
        _refuse(ctx, "add_to_cart", args, err, outcome="error")
    cart = _cart(ctx, create=True)
    if cart.items and cart.restaurant_id != r.id:
        if not data.replace_cart:
            _refuse(ctx, "add_to_cart", args, Refusal(
                "DIFFERENT_RESTAURANT",
                f"Your cart has items from {cart.restaurant.name}. A cart holds one restaurant at a time.",
                details={"cart_restaurant_id": cart.restaurant_id, "requested_restaurant_id": r.id},
                next_step="Ask the user if they want to empty the cart; if yes, call add_to_cart again "
                          "with replace_cart=true."))
        cart.items.clear()

    existing = next((i for i in cart.items if i.dish_id == dish.id), None)
    new_qty = (existing.quantity if existing else 0) + data.quantity
    if new_qty > MAX_QTY:
        _refuse(ctx, "add_to_cart", args, InvalidInput(
            "INVALID_QUANTITY", f"At most {MAX_QTY} of one dish per order (would be {new_qty})."), outcome="error")
    if existing:
        existing.quantity = new_qty
    else:
        existing = CartItem(user_id=ctx.user.id, dish_id=dish.id, quantity=data.quantity, dish=dish)
        cart.items.append(existing)
    if data.spice_pref is not None or note is not None:  # chosen in the size sheet (web app); MCP never sends them
        existing.spice_pref = None if data.spice_pref == "as_made" else data.spice_pref
        existing.cooking_note = note
    cart.restaurant_id = r.id
    cart.restaurant = r
    cart.version += 1
    ctx.db.flush()
    out = build_cart_out(ctx, cart)
    audit.record(ctx, "add_to_cart", args, details={"cart_total": out.bill.total if out.bill else 0,
                                                    "cart_version": cart.version})
    ctx.db.commit()
    return out


def view_cart(ctx: Ctx) -> CartOut:
    out = build_cart_out(ctx, _cart(ctx))
    audit.record(ctx, "view_cart", {}, details={"items": out.item_count,
                                                 "total": out.bill.total if out.bill else 0})
    ctx.db.commit()
    return out


def update_cart_item(ctx: Ctx, dish_id: str, quantity: int) -> CartOut:
    """Set the quantity of a dish already in the cart ("make it two"); 0 removes it.
    Lowering or removing is always allowed; it can only make the cart safer and cheaper."""
    args = {"dish_id": dish_id, "quantity": quantity}
    cart = _cart(ctx)
    item = next((i for i in cart.items if i.dish_id == dish_id), None) if cart else None
    if item is None:
        _refuse(ctx, "update_cart_item", args, NotFound(
            "NOT_IN_CART", f"{dish_id} is not in your cart.", next_step="Use add_to_cart to add it."),
            outcome="error")
    if not 0 <= quantity <= MAX_QTY:
        _refuse(ctx, "update_cart_item", args, InvalidInput(
            "INVALID_QUANTITY", f"Quantity must be 0 to {MAX_QTY}."), outcome="error")
    if quantity == 0:
        cart.items.remove(item)
    else:
        item.quantity = quantity
    if not cart.items:
        cart.restaurant_id = None
        cart.restaurant = None
    cart.version += 1
    ctx.db.flush()
    out = build_cart_out(ctx, cart)
    audit.record(ctx, "update_cart_item", args, details={"cart_version": cart.version})
    ctx.db.commit()
    return out


def set_item_options(ctx: Ctx, dish_id: str, data: CartItemOptionsIn) -> CartOut:
    """Owner audit P2.15: the spice request and the cooking note of a dish in the cart. They are requests to the
    kitchen, so they never change what is safe (the dish's own allergens and diet decide that, and an unsafe dish
    cannot be in the cart at all). The cart version and hash change, so an earlier preview stops working."""
    args = {"dish_id": dish_id, "spice_pref": data.spice_pref, "has_note": bool(data.cooking_note)}
    cart = _cart(ctx)
    item = next((i for i in cart.items if i.dish_id == dish_id), None) if cart else None
    if item is None:
        _refuse(ctx, "set_item_options", args, NotFound(
            "NOT_IN_CART", f"{dish_id} is not in your cart.", next_step="Add it first."), outcome="error")
    try:
        note = checked_note(data.cooking_note)
    except ServiceError as err:
        _refuse(ctx, "set_item_options", args, err, outcome="error")
    item.spice_pref = None if data.spice_pref in (None, "as_made") else data.spice_pref
    item.cooking_note = note
    cart.version += 1
    ctx.db.flush()
    out = build_cart_out(ctx, cart)
    audit.record(ctx, "set_item_options", args, details={"cart_version": cart.version})
    ctx.db.commit()
    return out


def clear_cart(ctx: Ctx) -> CartOut:
    cart = _cart(ctx)
    if cart is not None:
        cart.items.clear()
        cart.restaurant_id = None
        cart.restaurant = None
        cart.version += 1
    ctx.db.flush()
    out = build_cart_out(ctx, cart)
    audit.record(ctx, "clear_cart", {})
    ctx.db.commit()
    return out

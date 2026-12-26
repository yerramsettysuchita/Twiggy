"""AI Eatlists: save the current cart under a name, reorder it later in one tap.

Reordering goes through add_to_cart, so every saved dish is re-checked against today's
profile, today's open/closed status and today's delivery area. A dish that became unsafe
is skipped with its reason, never added.
"""

from __future__ import annotations

from sqlalchemy import func, select

from ..models import Eatlist
from ..schemas import AddToCartIn, EatlistOut, ReorderOut
from . import audit
from .cart import _cart, add_to_cart, build_cart_out, clear_cart
from .context import Ctx
from .errors import InvalidInput, NotFound, ServiceError


def _out(e: Eatlist) -> EatlistOut:
    return EatlistOut(id=e.id, name=e.name, restaurant_id=e.restaurant_id, items=e.items,
                      created_at=e.created_at.isoformat())


def save_from_cart(ctx: Ctx, name: str) -> EatlistOut:
    cart = _cart(ctx)
    if cart is None or not cart.items:
        raise InvalidInput("CART_EMPTY", "Add dishes to the cart before saving an eatlist.")
    name = name.strip()
    e = ctx.db.scalar(select(Eatlist).where(Eatlist.user_id == ctx.user.id, Eatlist.name == name))
    if e is None:
        e = Eatlist(user_id=ctx.user.id, name=name)
        ctx.db.add(e)
    e.restaurant_id = cart.restaurant_id
    e.items = [{"dish_id": i.dish_id, "quantity": i.quantity} for i in cart.items]
    audit.record(ctx, "save_eatlist", {"name": name, "items": len(e.items)})
    ctx.db.commit()
    return _out(e)


def list_eatlists(ctx: Ctx) -> list[EatlistOut]:
    return [_out(e) for e in ctx.db.scalars(
        select(Eatlist).where(Eatlist.user_id == ctx.user.id).order_by(Eatlist.updated_at.desc()))]


def reorder(ctx: Ctx, name: str) -> ReorderOut:
    # case-insensitive, so "order my monday light lunch" finds "Monday light lunch"
    e = ctx.db.scalar(select(Eatlist).where(Eatlist.user_id == ctx.user.id,
                                            func.lower(Eatlist.name) == name.strip().lower()))
    if e is None:
        audit.record(ctx, "reorder_eatlist", {"name": name}, outcome="error", blocked_reason="EATLIST_NOT_FOUND")
        ctx.db.commit()
        raise NotFound("EATLIST_NOT_FOUND", f"No eatlist called '{name}'.")
    clear_cart(ctx)
    added, skipped = [], []
    for item in e.items:
        try:
            add_to_cart(ctx, AddToCartIn(dish_id=item["dish_id"], quantity=item["quantity"]))
            added.append(item["dish_id"])
        except ServiceError as err:  # each refusal is already in the audit log
            skipped.append({"dish_id": item["dish_id"], "code": err.code, "reason": err.message})
    audit.record(ctx, "reorder_eatlist", {"name": e.name}, details={"added": added, "skipped": skipped})
    ctx.db.commit()
    return ReorderOut(cart=build_cart_out(ctx, _cart(ctx)), added=added, skipped=skipped)

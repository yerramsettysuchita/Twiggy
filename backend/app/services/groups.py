"""Group order room (Phase 4.5 Batch C).

A host (a Twiggy account) opens a room for one restaurant and shares its link. Members join with a name, diet and
allergies, no account needed, and pick dishes. Rules, all here in the service:
- The code is the room's id and secret: secrets.token_urlsafe(9) (72 random bits). Rooms live 2 hours. At most 8
  people (host included), 5 new rooms per host per hour, 20 joins per network per hour, 40 items per room.
- Every dish added must be safe for EVERY person in the room (the same check_dish_for_all as group_safe search).
- When someone joins later and cannot eat a dish already in the room, the dish is FLAGGED with their reason, not
  removed: the host confirms the removal. Checkout is refused while anything is flagged.
- Live total = the honest bill (food + one delivery fee + GST) from the host's address. The split is per person:
  their own food plus a share of delivery and GST in proportion to their food. UPI links go to the host's own UPI id
  (optional): Twiggy never handles that money.
- Checkout copies the room into the HOST's cart through add_to_cart (the host's passport, the open and delivery
  checks run again), and the order then goes through the normal preview and confirmation id. Only the host pays.
Member keys are 32 random bytes, stored hashed, valid only for their room. The live channel (SSE) sends only the
room's version number; the state itself is read with the host's login or the member key.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from urllib.parse import quote

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import utcnow
from ..models import AuthAttempt, Dish, GroupItem, GroupMember, GroupRoom, Order, Restaurant, User
from ..schemas import AddToCartIn, CartOut
from . import audit
from .billing import compute_bill, make_line
from .cart import add_to_cart, clear_cart
from .catalog import deliverability, distance_km
from .context import Ctx
from .errors import Conflict, Forbidden, InvalidInput, NotFound, Refusal, TooManyRequests
from .safety import DietProfile, check_dish_for_all, normalize_allergens, normalize_diet

ROOM_HOURS = 2
MAX_PEOPLE = 8
MAX_ITEMS = 40
ROOMS_PER_HOST_PER_HOUR = 5
JOINS_PER_IP_PER_HOUR = 20


# ---------------------------------------------------------------- helpers

def _hash(settings: Settings, token: str) -> str:
    return hashlib.sha256(f"{settings.jwt_or_token_pepper or 'twiggy-dev'}|group|{token}".encode()).hexdigest()


def _room(db: Session, code: str) -> GroupRoom:
    room = db.get(GroupRoom, code) if code and len(code) <= 24 else None
    if room is None:
        raise NotFound("ROOM_NOT_FOUND", "This group order does not exist. Check the link with the host.")
    return room


def _live(room: GroupRoom) -> None:
    if room.expires_at <= utcnow():
        raise Conflict("ROOM_EXPIRED", "This group order has ended (rooms last 2 hours). The host can start a new one.")
    if room.status == "ordered":
        raise Conflict("ROOM_ORDERED", "The host already placed this group order.")


def _open(room: GroupRoom) -> None:
    _live(room)
    if room.status != "open":
        raise Conflict("ROOM_AT_CHECKOUT", "The host is checking out. Ask them to reopen the room to change it.")


def _bump(room: GroupRoom) -> None:
    room.version = (room.version or 0) + 1


def _members(db: Session, room: GroupRoom) -> list[GroupMember]:
    return list(db.scalars(select(GroupMember).where(GroupMember.room_code == room.code).order_by(GroupMember.id)))


def _items(db: Session, room: GroupRoom) -> list[GroupItem]:
    return list(db.scalars(select(GroupItem).where(GroupItem.room_code == room.code).order_by(GroupItem.id)))


def _profile(m: GroupMember) -> DietProfile:
    return DietProfile(m.diet, frozenset(m.allergens or []), label=m.name)


def _host_ctx(db: Session, settings: Settings, room: GroupRoom, actor: str = "group") -> Ctx:
    return Ctx(db, db.get(User, room.host_user_id), settings, actor)


def _verdict(profiles: list[DietProfile], d: Dish):
    return check_dish_for_all(profiles, name=d.name, veg_type=d.veg_type, jain_friendly=d.jain_friendly,
                              allergens=d.allergens or [])


class Viewer:
    """Who is looking: the host (signed in) or a member (room key)."""

    def __init__(self, member: GroupMember, is_host: bool):
        self.member, self.is_host = member, is_host


def viewer_for(db: Session, settings: Settings, room: GroupRoom, user: User | None, member_key: str | None) -> Viewer:
    members = _members(db, room)
    if user is not None and user.id == room.host_user_id:
        host = next(m for m in members if m.is_host)
        return Viewer(host, True)
    if member_key:
        h = _hash(settings, member_key)
        m = next((m for m in members if m.token_hash == h), None)
        if m is not None:
            return Viewer(m, False)
    raise Forbidden("NOT_IN_ROOM", "Join this group order first.")


# ---------------------------------------------------------------- create and join

def create_room(ctx: Ctx, restaurant_id: str, title: str = "", budget: int | None = None,
                upi_id: str | None = None) -> GroupRoom:
    r = ctx.db.get(Restaurant, restaurant_id)
    if r is None:
        raise NotFound("RESTAURANT_NOT_FOUND", f"No restaurant {restaurant_id}.")
    if not r.is_open:
        raise Refusal("RESTAURANT_CLOSED", f"{r.name} is closed right now, so it cannot take a group order.")
    ok, why = deliverability(ctx, r)
    if not ok:
        raise Refusal("OUTSIDE_DELIVERY_AREA", why or "This restaurant does not deliver to your address.")
    recent = ctx.db.scalar(select(func.count()).select_from(GroupRoom).where(
        GroupRoom.host_user_id == ctx.user.id, GroupRoom.created_at >= utcnow() - timedelta(hours=1)))
    if recent >= ROOMS_PER_HOST_PER_HOUR:
        raise TooManyRequests("TOO_MANY_ROOMS", "You started several group orders in the last hour. Use one of those.",
                              retry_after=600)
    room = GroupRoom(code=secrets.token_urlsafe(9), host_user_id=ctx.user.id, restaurant_id=r.id,
                     title=(title or "").strip()[:60] or f"Group order from {r.name}", budget=budget,
                     upi_id=(upi_id or "").strip() or None, expires_at=utcnow() + timedelta(hours=ROOM_HOURS))
    ctx.db.add(room)
    ctx.db.flush()
    ctx.db.add(GroupMember(room_code=room.code, name=(ctx.user.name or "Host").strip()[:40] or "Host",
                           diet=ctx.user.diet, allergens=list(ctx.user.allergens or []), is_host=True))
    audit.record(ctx, "group_create", {"restaurant_id": r.id, "budget": budget})
    ctx.db.commit()
    return room


def _join_limit(db: Session, ip: str) -> None:
    n = db.scalar(select(func.count()).select_from(AuthAttempt).where(
        AuthAttempt.ip == ip, AuthAttempt.kind == "group_join", AuthAttempt.created_at >= utcnow() - timedelta(hours=1)))
    if n >= JOINS_PER_IP_PER_HOUR:
        raise TooManyRequests("TOO_MANY_JOINS", "Too many joins from this network. Try again later.", retry_after=900)
    db.add(AuthAttempt(ip=ip, kind="group_join", success=True))


def join(db: Session, settings: Settings, code: str, name: str, diet: str, allergens: list[str], ip: str) -> tuple[str, GroupMember]:
    room = _room(db, code)
    _open(room)
    name = " ".join((name or "").split())[:40]
    if not name:
        raise InvalidInput("NAME_REQUIRED", "Add your name so the group knows who picked what.")
    diet = normalize_diet(diet)
    allergens = normalize_allergens(allergens)
    members = _members(db, room)
    if len(members) >= MAX_PEOPLE:
        raise Conflict("ROOM_FULL", f"This group order is full ({MAX_PEOPLE} people).")
    _join_limit(db, ip)
    key = secrets.token_urlsafe(32)
    m = GroupMember(room_code=room.code, name=name, diet=diet, allergens=allergens, token_hash=_hash(settings, key))
    db.add(m)
    db.flush()
    # a stricter newcomer: flag (never silently drop) what they cannot eat; the host confirms each removal
    flagged = 0
    for it in _items(db, room):
        if it.flagged_by is not None:
            continue
        v = _verdict([_profile(m)], db.get(Dish, it.dish_id))
        if not v.safe:
            it.flagged_by, it.flag_reason = m.id, "; ".join(r["message"] for r in v.reasons)[:300]
            flagged += 1
    _bump(room)
    audit.record(_host_ctx(db, settings, room), "group_join", {"member": name, "diet": diet, "flagged": flagged})
    _notify_host(db, settings, room, f"join:{m.id}", member=name, dish="joined the room")
    db.commit()
    return key, m


def _notify_host(db: Session, settings: Settings, room: GroupRoom, key: str, **params) -> None:
    from .notify import notify
    try:
        notify(db, settings, db.get(User, room.host_user_id), "group_order_activity",
               dedupe_key=f"group:{room.code}:{key}", group=room.title, group_id=room.code, **params)
    except Exception:  # noqa: BLE001 - a notification never breaks the room
        pass


# ---------------------------------------------------------------- items

def menu(db: Session, settings: Settings, room: GroupRoom) -> dict:
    """The room restaurant's dishes that are safe for everyone in the room, best rated first."""
    members = _members(db, room)
    profiles = [_profile(m) for m in members]
    dishes = list(db.scalars(select(Dish).where(Dish.restaurant_id == room.restaurant_id).order_by(Dish.id)))
    safe, unsafe = [], 0
    for d in dishes:
        if _verdict(profiles, d).safe:
            safe.append({"dish_id": d.id, "name": d.name, "price": d.price, "veg_type": d.veg_type,
                         "rating": d.rating, "spice_level": d.spice_level})
        else:
            unsafe += 1
    safe.sort(key=lambda x: (-x["rating"], x["price"]))
    return {"dishes": safe, "hidden_unsafe": unsafe, "people": len(members),
            "note": f"Only dishes safe for all {len(members)} people. {unsafe} dishes are hidden because someone "
                    "here cannot eat them."}


def add_item(db: Session, settings: Settings, room: GroupRoom, viewer: Viewer, dish_id: str, quantity: int) -> None:
    _open(room)
    d = db.get(Dish, dish_id)
    if d is None or d.restaurant_id != room.restaurant_id:
        raise InvalidInput("DISH_NOT_IN_ROOM", "That dish is not on this restaurant's menu.")
    if len(_items(db, room)) >= MAX_ITEMS:
        raise Conflict("ROOM_ITEMS_FULL", f"This room already has {MAX_ITEMS} items.")
    v = _verdict([_profile(m) for m in _members(db, room)], d)
    host = _host_ctx(db, settings, room)
    if not v.safe:
        why = "; ".join(r["message"] for r in v.reasons)
        audit.record(host, "group_add", {"member": viewer.member.name, "dish_id": d.id}, outcome="blocked",
                     blocked_reason=why[:300])
        db.commit()
        raise Refusal("NOT_SAFE_FOR_GROUP", f"{d.name} is not safe for everyone here: {why}.")
    it = GroupItem(room_code=room.code, member_id=viewer.member.id, dish_id=d.id, quantity=quantity)
    db.add(it)
    db.flush()
    _bump(room)
    audit.record(host, "group_add", {"member": viewer.member.name, "dish_id": d.id, "quantity": quantity})
    if not viewer.is_host:
        _notify_host(db, settings, room, f"item:{it.id}", member=viewer.member.name, dish=d.name)
    db.commit()


def remove_item(db: Session, settings: Settings, room: GroupRoom, viewer: Viewer, item_id: int) -> None:
    """A member removes their own pick; the host removes any (this is how a flagged dish is confirmed gone)."""
    _open(room)
    it = db.get(GroupItem, item_id)
    if it is None or it.room_code != room.code:
        raise NotFound("ITEM_NOT_FOUND", "That item is not in this room any more.")
    if not viewer.is_host and it.member_id != viewer.member.id:
        raise Forbidden("NOT_YOUR_ITEM", "Only the person who picked it, or the host, can remove it.")
    flagged = it.flagged_by is not None
    db.delete(it)
    _bump(room)
    audit.record(_host_ctx(db, settings, room), "group_remove",
                 {"member": viewer.member.name, "dish_id": it.dish_id, "confirmed_flag": flagged})
    db.commit()


def remove_member(db: Session, settings: Settings, room: GroupRoom, viewer: Viewer, member_id: int) -> None:
    _open(room)
    if not viewer.is_host:
        raise Forbidden("HOST_ONLY", "Only the host can remove someone.")
    m = db.get(GroupMember, member_id)
    if m is None or m.room_code != room.code or m.is_host:
        raise NotFound("MEMBER_NOT_FOUND", "That person is not in this room.")
    for it in _items(db, room):
        if it.member_id == m.id:
            db.delete(it)
        elif it.flagged_by == m.id:
            it.flagged_by, it.flag_reason = None, None
    db.delete(m)
    _bump(room)
    audit.record(_host_ctx(db, settings, room), "group_remove_member", {"member": m.name})
    db.commit()


def update_room(db: Session, settings: Settings, room: GroupRoom, viewer: Viewer, *, budget: int | None,
                upi_id: str | None, reopen: bool = False) -> None:
    if not viewer.is_host:
        raise Forbidden("HOST_ONLY", "Only the host can change the budget.")
    _live(room)
    if reopen and room.status == "checkout":
        room.status = "open"
    room.budget = budget
    room.upi_id = (upi_id or "").strip() or None
    _bump(room)
    db.commit()


def suggest_combo(db: Session, settings: Settings, room: GroupRoom, viewer: Viewer) -> int:
    """For each person who has not picked yet: the best rated dish safe for everyone, within an even share of the
    budget (food only, leaving room for delivery and GST). Deterministic; returns how many were added."""
    _open(room)
    if not viewer.is_host:
        raise Forbidden("HOST_ONLY", "Only the host can fill the room with a combo.")
    members = _members(db, room)
    picked = {it.member_id for it in _items(db, room)}
    dishes = menu(db, settings, room)["dishes"]
    if not dishes:
        raise Refusal("NO_SAFE_DISH", "Nothing on this menu is safe for everyone here.")
    cap = None
    if room.budget:
        spent = sum(db.get(Dish, it.dish_id).price * it.quantity for it in _items(db, room))
        waiting = max(1, sum(1 for m in members if m.id not in picked))
        cap = max(0, int((room.budget * 0.8 - spent) / waiting))  # about 20 % kept for delivery and GST
    added = 0
    for m in members:
        if m.id in picked:
            continue
        options = [d for d in dishes if cap is None or d["price"] <= cap] or ([min(dishes, key=lambda d: d["price"])]
                                                                               if cap is not None else [])
        if not options:
            continue
        choice = options[added % len(options)] if len(options) > 1 else options[0]  # vary the picks a little
        db.add(GroupItem(room_code=room.code, member_id=m.id, dish_id=choice["dish_id"], quantity=1))
        added += 1
    if added:
        _bump(room)
        audit.record(_host_ctx(db, settings, room), "group_combo", {"added": added, "budget": room.budget})
    db.commit()
    return added


# ---------------------------------------------------------------- state, split, checkout

def state(db: Session, settings: Settings, room: GroupRoom, viewer: Viewer) -> dict:
    members = _members(db, room)
    items = _items(db, room)
    host = db.get(User, room.host_user_id)
    r = db.get(Restaurant, room.restaurant_id)
    km = distance_km(Ctx(db, host, settings, "group"), r)
    by_member = {m.id: m for m in members}
    lines, rows = [], []
    for it in items:
        d = db.get(Dish, it.dish_id)
        line = make_line(d.id, d.name, d.price, it.quantity)
        lines.append(line)
        rows.append({"id": it.id, "dish_id": d.id, "name": d.name, "quantity": it.quantity, "price": d.price,
                     "line_total": line.line_total, "member_id": it.member_id,
                     "member": by_member[it.member_id].name if it.member_id in by_member else "?",
                     "flagged": it.flagged_by is not None, "flag_reason": it.flag_reason,
                     "flagged_by": by_member[it.flagged_by].name if it.flagged_by in by_member else None,
                     "mine": it.member_id == viewer.member.id})
    bill = compute_bill(lines, km) if lines else None
    total = bill.total if bill else 0
    food = bill.subtotal if bill else 0
    fees = total - food
    split, given = [], 0
    for i, m in enumerate(members):
        own = sum(row["line_total"] for row in rows if row["member_id"] == m.id)
        share = round(fees * own / food) if food else 0
        amount = own + share
        given += amount
        split.append({"member_id": m.id, "name": m.name, "is_host": m.is_host, "food": own, "fees_share": share,
                      "amount": amount})
    if split and total:
        next(s for s in split if s["is_host"])["amount"] += total - given  # rounding stays with the host
    host_name = next((m.name for m in members if m.is_host), "Host")
    for s in split:
        s["upi_link"] = (f"upi://pay?pa={quote(room.upi_id)}&pn={quote(host_name)}&am={s['amount']}&cu=INR"
                         f"&tn={quote('Twiggy group order')}") if room.upi_id and not s["is_host"] and s["amount"] else None
    expired = room.expires_at <= utcnow()
    return {
        "code": room.code, "title": room.title, "version": room.version,
        "status": "expired" if expired and room.status != "ordered" else room.status,
        "expires_at": room.expires_at.isoformat(), "restaurant_id": r.id, "restaurant_name": r.name,
        "restaurant_open": r.is_open, "budget": room.budget, "upi_id": room.upi_id if viewer.is_host else None,
        "has_upi": bool(room.upi_id), "order_id": room.order_id,
        "me": {"member_id": viewer.member.id, "name": viewer.member.name, "is_host": viewer.is_host},
        "members": [{"id": m.id, "name": m.name, "diet": m.diet, "allergens": m.allergens or [], "is_host": m.is_host}
                    for m in members],
        "max_people": MAX_PEOPLE, "items": rows, "flagged_count": sum(1 for x in rows if x["flagged"]),
        "bill": bill.model_dump() if bill else None, "total": total,
        "over_budget_by": max(0, total - room.budget) if room.budget else 0,
        "split": split,
        "split_rule": "Each person pays their own food plus a share of delivery and GST in proportion to their food. "
                      "The host pays Twiggy for the whole order; UPI links go straight to the host, not to Twiggy.",
    }


def checkout(ctx: Ctx, room: GroupRoom) -> CartOut:
    """The host's yes starts here: the room becomes the host's cart (every check runs again), then the normal
    preview and confirmation id. Refused while a flag waits for the host or the total is over the group budget."""
    if ctx.user.id != room.host_user_id:
        raise Forbidden("HOST_ONLY", "Only the host can check out.")
    _live(room)
    items = _items(ctx.db, room)
    if not items:
        raise InvalidInput("ROOM_EMPTY", "Nobody has picked a dish yet.")
    if any(it.flagged_by is not None for it in items):
        raise Refusal("FLAGS_WAITING", "Some dishes are flagged as unsafe for someone here. Remove them first.")
    s = state(ctx.db, ctx.settings, room, viewer_for(ctx.db, ctx.settings, room, ctx.user, None))
    if room.budget and s["total"] > room.budget:
        raise Refusal("OVER_GROUP_BUDGET", f"The total Rs {s['total']} is Rs {s['total'] - room.budget} over the group "
                                           f"budget of Rs {room.budget}. Remove something or raise the budget.")
    qty: dict[str, int] = {}
    for it in items:
        qty[it.dish_id] = qty.get(it.dish_id, 0) + it.quantity
    clear_cart(ctx)
    out = None
    for i, (dish_id, q) in enumerate(qty.items()):
        out = add_to_cart(ctx, AddToCartIn(dish_id=dish_id, quantity=min(q, 20), replace_cart=i == 0))
    room.status = "checkout"
    _bump(room)
    audit.record(ctx, "group_checkout", {"code": room.code[:4] + "...", "items": len(items), "total": s["total"]})
    ctx.db.commit()
    return out


def placed(ctx: Ctx, room: GroupRoom, order_id: str) -> None:
    """The host placed the order (through the confirmation id): link it so members see it. Only an order of the
    host's, for this restaurant, placed after the room opened."""
    if ctx.user.id != room.host_user_id:
        raise Forbidden("HOST_ONLY", "Only the host's order can close the room.")
    o = ctx.db.get(Order, order_id)
    if o is None or o.user_id != ctx.user.id or o.restaurant_id != room.restaurant_id or o.placed_at < room.created_at:
        raise InvalidInput("ORDER_NOT_FOR_ROOM", "That order does not belong to this group order.")
    room.status, room.order_id = "ordered", o.id
    _bump(room)
    audit.record(ctx, "group_placed", {"order_id": o.id})
    ctx.db.commit()


def version(db: Session, code: str) -> tuple[int, str] | None:
    room = db.get(GroupRoom, code)
    return (room.version, room.status) if room else None

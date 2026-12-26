"""Saved delivery addresses: several per user, one default.

- An address is the user's own words (flat, building, street, landmark, pincode, a Home / Work / Other label) and the
  exact point they confirmed on the map. The point must be inside a city Twiggy serves: within DELIVERY_RADIUS_KM
  of that city's centre, the same service area every restaurant was checked against (Day 3 decision 1). Outside
  it the answer is an honest "we do not deliver there yet" with the cities we do serve, never a silent move.
- The default address is copied onto the user row (city, address text, lat, lng). Every ETA, delivery fee, cart,
  order and MCP tool already reads those fields, so they all use the exact address without a second code path,
  and place_order still takes no address from any client: it comes from the profile only.
- Typical delivery time for the header: the median ETA range of the open restaurants in the user's city, measured
  from the delivery point (the same eta_range formula the menus use).
"""

from __future__ import annotations

import statistics

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Address, Dish, Restaurant, User
from ..schemas import AddressIn, AddressOut, EtaRange
from . import audit
from .context import Ctx
from .errors import InvalidInput, NotFound
from .geo import CITY_CENTRES, eta_label, eta_range, haversine_km, normalize_city

MAX_ADDRESSES = 10


def city_centre_address(city: str) -> str:
    return f"City centre, {city}"


def nearest_city(lat: float, lng: float) -> tuple[str, float]:
    """The served city whose centre is closest to the point, and the distance in km."""
    return min(((c, haversine_km(clat, clng, lat, lng)) for c, (clat, clng) in CITY_CENTRES.items()),
               key=lambda x: x[1])


def service_area(lat: float, lng: float, radius_km: float) -> dict:
    city, km = nearest_city(lat, lng)
    return {"city": city if km <= radius_km else None, "nearest_city": city, "km_from_centre": round(km, 2),
            "inside": km <= radius_km}


def one_line(a: Address) -> str:
    parts = [a.flat, a.building, a.street] + ([f"near {a.landmark}"] if a.landmark else [])
    return ", ".join(p for p in parts if p) + f", {a.city} {a.pincode}"


def address_out(a: Address, default_id: int | None) -> AddressOut:
    return AddressOut(
        id=a.id, label=a.label, flat=a.flat, building=a.building, street=a.street, landmark=a.landmark,
        pincode=a.pincode, city=a.city, lat=a.lat, lng=a.lng, source=a.source, is_default=a.id == default_id,
        one_line=one_line(a), km_from_centre=round(haversine_km(*CITY_CENTRES[a.city], a.lat, a.lng), 2))


def _clean(text: str) -> str:
    """One line, no control characters: this text is printed on the order and read by the rider."""
    return " ".join("".join(ch for ch in text if ch.isprintable()).split())


def _validated(ctx: Ctx, data: AddressIn) -> dict:
    try:
        city = normalize_city(data.city)
    except ValueError:
        raise InvalidInput("UNSUPPORTED_CITY", f"Twiggy does not deliver in {data.city!r} yet. It delivers in "
                           f"{', '.join(CITY_CENTRES)}.", details={"served_cities": list(CITY_CENTRES)})
    km = haversine_km(*CITY_CENTRES[city], data.lat, data.lng)
    radius = ctx.settings.delivery_radius_km
    if km > radius:
        near, near_km = nearest_city(data.lat, data.lng)
        raise InvalidInput(
            "OUTSIDE_SERVICE_AREA",
            f"That point is {km:.1f} km from the {city} centre. Twiggy delivers within {radius:g} km of the centre "
            f"of {', '.join(CITY_CENTRES)}. Move the pin closer or pick a city we serve.",
            details={"city": city, "km_from_centre": round(km, 2), "radius_km": radius,
                     "nearest_city": near, "nearest_km": round(near_km, 2), "served_cities": list(CITY_CENTRES)})
    fields = {k: _clean(getattr(data, k)) for k in ("flat", "building", "street", "landmark")}
    if not fields["flat"] or len(fields["street"]) < 2:
        raise InvalidInput("ADDRESS_INCOMPLETE", "Add the flat or house number and the street or area.")
    return {**fields, "label": data.label, "pincode": data.pincode, "city": city, "lat": data.lat, "lng": data.lng,
            "source": data.source}


def apply_default(user: User, a: Address | None) -> None:
    """Deliver to this saved address from now on (or, with None, to the city centre until a new one is saved)."""
    if a is None:
        user.default_address_id = None
        user.address = city_centre_address(user.city)
        user.lat, user.lng = CITY_CENTRES[user.city]
        return
    user.default_address_id = a.id
    user.city, user.address, user.lat, user.lng = a.city, one_line(a), a.lat, a.lng


def _own(ctx: Ctx, address_id: int) -> Address:
    a = ctx.db.get(Address, address_id)
    if a is None or a.user_id != ctx.user.id:  # another user's address is "not found", never "forbidden"
        raise NotFound("ADDRESS_NOT_FOUND", "No such saved address on your account.")
    return a


def list_addresses(ctx: Ctx) -> list[AddressOut]:
    return [address_out(a, ctx.user.default_address_id) for a in ctx.user.addresses]


def create(ctx: Ctx, data: AddressIn) -> AddressOut:
    if len(ctx.user.addresses) >= MAX_ADDRESSES:
        raise InvalidInput("ADDRESS_LIMIT", f"You can save up to {MAX_ADDRESSES} addresses. Delete one first.")
    a = Address(user_id=ctx.user.id, **_validated(ctx, data))
    ctx.db.add(a)
    ctx.db.flush()
    ctx.user.addresses.append(a)
    if data.make_default or ctx.user.default_address_id is None:
        apply_default(ctx.user, a)
    audit.record(ctx, "address_saved", {"address_id": a.id, "city": a.city, "label": a.label, "source": a.source,
                                        "default": ctx.user.default_address_id == a.id})
    ctx.db.commit()
    return address_out(a, ctx.user.default_address_id)


def replace(ctx: Ctx, address_id: int, data: AddressIn) -> AddressOut:
    a = _own(ctx, address_id)
    for k, v in _validated(ctx, data).items():
        setattr(a, k, v)
    if data.make_default or ctx.user.default_address_id == a.id:
        apply_default(ctx.user, a)  # the default changed: the delivery point follows
    audit.record(ctx, "address_updated", {"address_id": a.id, "city": a.city})
    ctx.db.commit()
    return address_out(a, ctx.user.default_address_id)


def set_default(ctx: Ctx, address_id: int) -> AddressOut:
    a = _own(ctx, address_id)
    apply_default(ctx.user, a)
    audit.record(ctx, "address_default", {"address_id": a.id, "city": a.city})
    ctx.db.commit()
    return address_out(a, a.id)


def delete(ctx: Ctx, address_id: int) -> list[AddressOut]:
    a = _own(ctx, address_id)
    was_default = ctx.user.default_address_id == a.id
    ctx.user.addresses.remove(a)
    ctx.db.delete(a)
    if was_default:  # the newest remaining address takes over; with none left, the city centre until a new one
        apply_default(ctx.user, ctx.user.addresses[-1] if ctx.user.addresses else None)
    audit.record(ctx, "address_deleted", {"address_id": address_id, "was_default": was_default})
    ctx.db.commit()
    return list_addresses(ctx)


def follow_city(user: User, city: str) -> None:
    """The profile's city changed (PATCH /api/me): deliver to the newest saved address there, or the centre."""
    user.city = city
    here = [a for a in user.addresses if a.city == city]
    apply_default(user, here[-1] if here else None)


# ---------------------------------------------------------------- typical delivery time (header)

_KITCHENS: dict[str, list[tuple[float, float, float]]] = {}  # city -> (lat, lng, median prep) of open restaurants


def _kitchens(db: Session, city: str) -> list[tuple[float, float, float]]:
    """The catalogue is read-only at runtime (seeded from the dataset), so this is computed once per city."""
    if city not in _KITCHENS:
        rows = db.execute(select(Restaurant.id, Restaurant.lat, Restaurant.lng)
                          .where(Restaurant.city == city, Restaurant.is_open.is_(True))).all()
        preps: dict[str, list[int]] = {}
        for rid, prep in db.execute(select(Dish.restaurant_id, Dish.prep_minutes)
                                    .where(Dish.restaurant_id.in_([r.id for r in rows]))):
            preps.setdefault(rid, []).append(prep)
        _KITCHENS[city] = [(r.lat, r.lng, statistics.median(preps.get(r.id) or [20])) for r in rows]
    return _KITCHENS[city]


def delivery_estimate(db: Session, user: User) -> EtaRange | None:
    kitchens = _kitchens(db, user.city)
    if not kitchens:
        return None
    from ..config import get_settings
    from . import rain
    wet = rain.raining(get_settings(), user)
    ranges = [eta_range(prep, haversine_km(lat, lng, user.lat, user.lng), wet) for lat, lng, prep in kitchens]
    low = int(statistics.median(r[0] for r in ranges))
    high = max(low + 1, int(statistics.median(r[1] for r in ranges)))
    return EtaRange(low_min=low, high_min=high, label=eta_label(low, high))

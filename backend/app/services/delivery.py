"""Delivery experience (Addendum 9): fictional riders, sub-stages, delivery OTP, routes.

Everything is deterministic and computed on read from the order row, so it survives restarts.
The public `status` keeps the official lifecycle (PLACED > ACCEPTED > PREPARING >
OUT_FOR_DELIVERY > DELIVERED); the finer `stage` lives in a separate detail field.

Timeline (simulated minutes after placing; ORDER_SIM_SPEED scales real time):
  0                      PLACED
  1                      ACCEPTED
  2                      PREPARING
  2 + prep * 0.5         RIDER_ASSIGNED     (status PREPARING)
  out - 2                AT_RESTAURANT      (status PREPARING)
  out = 2 + prep         PICKED_UP          (status OUT_FOR_DELIVERY)
  out + travel * 0.8     ARRIVING           (status OUT_FOR_DELIVERY)
  out + travel           AT_DOOR            (status OUT_FOR_DELIVERY): waiting for the delivery OTP
  handover               DELIVERED          OTP entered by the rider (POST /handover), or contactless
                                            (left at the door on arrival), or, in the unattended
                                            simulator, AUTO_HANDOVER minutes after arrival.
Rider safety: no countdown timers anywhere, and the ETA is never promised below the formula.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import secrets
from functools import lru_cache

from ..config import DATA_DIR, Settings
from .geo import haversine_km

ROUTES_FILE = DATA_DIR / "routes.json"
AUTO_HANDOVER_MIN = 3.0  # unattended simulator: the customer "reads out" the OTP 3 simulated minutes after arrival
INSTRUCTIONS = {"leave_at_door": "Leave at the door", "no_bell": "Do not ring the bell",
                "call_on_arrival": "Call on arrival", "avoid_calling": "Avoid calling; message instead"}
STAGE_LABELS = {
    "PLACED": "Order placed", "ACCEPTED": "Restaurant accepted", "PREPARING": "Kitchen is preparing",
    "RIDER_ASSIGNED": "Rider assigned", "AT_RESTAURANT": "Rider at the restaurant",
    "PICKED_UP": "Picked up, on the way", "ARRIVING": "Arriving", "AT_DOOR": "At your door: share your OTP",
    "DELIVERED": "Delivered", "CANCELLED": "Cancelled",
}

# Fictional riders: invented names, initials avatars, no photos, no real people.
RIDERS = [
    ("RD01", "Arjun K.", "e-bike", 4.8), ("RD02", "Meera S.", "scooter", 4.9), ("RD03", "Imran P.", "bike", 4.7),
    ("RD04", "Kavya R.", "e-bike", 4.8), ("RD05", "Rohit D.", "bike", 4.6), ("RD06", "Farah N.", "scooter", 4.9),
    ("RD07", "Suresh V.", "bicycle", 4.7), ("RD08", "Ananya T.", "e-bike", 4.8), ("RD09", "Vikram J.", "bike", 4.5),
    ("RD10", "Lakshmi M.", "scooter", 4.9), ("RD11", "Joseph A.", "e-bike", 4.7), ("RD12", "Pooja G.", "bike", 4.8),
    ("RD13", "Karthik B.", "scooter", 4.6), ("RD14", "Nisha Y.", "e-bike", 4.9), ("RD15", "Aman H.", "bike", 4.7),
    ("RD16", "Divya L.", "scooter", 4.8), ("RD17", "Sameer Q.", "e-bike", 4.6), ("RD18", "Revathi C.", "bike", 4.8),
    ("RD19", "Harpreet O.", "scooter", 4.7), ("RD20", "Gaurav F.", "e-bike", 4.9), ("RD21", "Zoya I.", "bike", 4.8),
    ("RD22", "Naveen U.", "scooter", 4.7), ("RD23", "Shreya W.", "e-bike", 4.9), ("RD24", "Tenzin E.", "bicycle", 4.8),
]
_BY_ID = {r[0]: r for r in RIDERS}


def assign_rider(order_id: str) -> str:
    """Deterministic: the same order always gets the same rider."""
    return RIDERS[int(hashlib.sha256(order_id.encode()).hexdigest(), 16) % len(RIDERS)][0]


def rider_card(rider_id: str | None) -> dict | None:
    if not rider_id or rider_id not in _BY_ID:
        return None
    rid, name, vehicle, rating = _BY_ID[rider_id]
    initials = "".join(p[0] for p in name.replace(".", "").split())[:2].upper()
    return {"id": rid, "name": name, "initials": initials, "vehicle": vehicle, "rating": rating,
            "contact": "Masked: chat goes through Twiggy; your number is never shared", "fictional": True}


# ---------- delivery OTP: stored as a salted hash; shown only to the order's owner ----------

def _otp_from(settings: Settings, order_id: str, salt: str) -> str:
    key = (settings.jwt_or_token_pepper or "twiggy-dev-otp").encode()
    digest = hmac.new(key, f"{order_id}:{salt}".encode(), hashlib.sha256).hexdigest()
    return f"{int(digest, 16) % 10000:04d}"


def _otp_hash(salt: str, otp: str) -> str:
    return hashlib.sha256(f"{salt}:{otp}".encode()).hexdigest()


def new_otp(settings: Settings, order_id: str) -> tuple[str, str]:
    """Returns (salt, otp_hash). The 4 digits themselves are never stored."""
    salt = secrets.token_hex(8)
    return salt, _otp_hash(salt, _otp_from(settings, order_id, salt))


def otp_for_owner(settings: Settings, order) -> str | None:
    """Re-derived on read (HMAC with the server pepper) so the owner can see it; never stored."""
    if not order.otp_salt:
        return None
    return _otp_from(settings, order.id, order.otp_salt)


def otp_matches(order, otp: str) -> bool:
    return bool(order.otp_salt and order.otp_hash) and hmac.compare_digest(
        _otp_hash(order.otp_salt, (otp or "").strip()), order.otp_hash)


# ---------- stages ----------

def milestones(prep_minutes: float, travel: float, auto_handover: float, contactless: bool) -> dict[str, float]:
    out_at = 2.0 + prep_minutes
    arrive = out_at + travel
    return {
        "PLACED": 0.0, "ACCEPTED": 1.0, "PREPARING": 2.0,
        "RIDER_ASSIGNED": 2.0 + prep_minutes * 0.5, "AT_RESTAURANT": max(2.0, out_at - 2.0),
        "PICKED_UP": out_at, "ARRIVING": out_at + travel * 0.8, "AT_DOOR": arrive,
        "DELIVERED": arrive if contactless else arrive + auto_handover,
    }


STAGE_ORDER = ["PLACED", "ACCEPTED", "PREPARING", "RIDER_ASSIGNED", "AT_RESTAURANT", "PICKED_UP", "ARRIVING",
               "AT_DOOR", "DELIVERED"]
PUBLIC_OF_STAGE = {"PLACED": "PLACED", "ACCEPTED": "ACCEPTED", "PREPARING": "PREPARING",
                   "RIDER_ASSIGNED": "PREPARING", "AT_RESTAURANT": "PREPARING", "PICKED_UP": "OUT_FOR_DELIVERY",
                   "ARRIVING": "OUT_FOR_DELIVERY", "AT_DOOR": "OUT_FOR_DELIVERY", "DELIVERED": "DELIVERED"}


def stage_at(ms: dict[str, float], elapsed: float, handed_over: bool) -> str:
    if handed_over:
        return "DELIVERED"
    stage = "PLACED"
    for s in STAGE_ORDER:
        if elapsed >= ms[s]:
            stage = s
    return stage


# ---------- routes: precomputed OSRM polylines, approximate curve fallback ----------

@lru_cache
def _routes() -> dict:
    try:
        return json.loads(ROUTES_FILE.read_text(encoding="utf-8")).get("routes", {})
    except (OSError, ValueError):
        return {}


@lru_cache
def _landmark_routes() -> dict:
    try:
        return json.loads(ROUTES_FILE.read_text(encoding="utf-8")).get("landmark_routes", {})
    except (OSError, ValueError):
        return {}


ROUTE_LABELS = {
    "osrm_precomputed": "Road route (OpenStreetMap, precomputed)",
    # "straight_line" is the MCP contract's code name for "no stored road route" (kept so track_order's output never
    # changes); since 26 Dec the line drawn is a smooth approximate curve, and the label says so
    "straight_line": "Approximate route (no stored road route for this address)",
}


def approximate_curve(start: tuple[float, float], end: tuple[float, float], points: int = 24) -> list[list[float]]:
    """A smooth stand-in for a road when no route is stored (owner audit P0.4): a quadratic Bezier from the
    restaurant to the door whose control point sits 15 % of the trip to one side of the midpoint, sampled at
    `points` + 1 points. Roads are rarely straight, so a gentle bend reads as "a route" without pretending to be
    one; it is always labelled approximate. The rider moves along this same line (point_along), so the icon never
    leaves the drawn route. Deterministic: the same order always gets the same curve."""
    (a_lat, a_lng), (b_lat, b_lng) = start, end
    m_lat, m_lng = (a_lat + b_lat) / 2, (a_lng + b_lng) / 2
    # the perpendicular of (d_lat, d_lng) is (-d_lng, d_lat); the bend always goes to the same side
    c_lat, c_lng = m_lat - (b_lng - a_lng) * 0.15, m_lng + (b_lat - a_lat) * 0.15
    out = []
    for i in range(points + 1):
        t = i / points
        u = 1 - t
        out.append([round(u * u * a_lat + 2 * u * t * c_lat + t * t * b_lat, 6),
                    round(u * u * a_lng + 2 * u * t * c_lng + t * t * b_lng, 6)])
    return out


def route_for(restaurant_id: str, start: tuple[float, float], end: tuple[float, float]) -> tuple[list, str]:
    """A stored road route when the delivery point is the city centre or one of the preset landmarks (within
    300 m of the route's end), else a smooth approximate curve (custom pins), labelled approximate in ROUTE_LABELS."""
    candidates = [_routes().get(restaurant_id)] + list(_landmark_routes().get(restaurant_id, {}).values())
    for r in candidates:
        if r and r.get("coords") and haversine_km(*r["coords"][-1], *end) <= 0.3:
            return r["coords"], "osrm_precomputed"
    return approximate_curve(start, end), "straight_line"


def point_along(coords: list, fraction: float) -> tuple[float, float]:
    fraction = min(1.0, max(0.0, fraction))
    if len(coords) < 2:
        return tuple(coords[0])
    seg = [haversine_km(*coords[i], *coords[i + 1]) for i in range(len(coords) - 1)]
    total = sum(seg)
    if total <= 0:
        return tuple(coords[-1])
    target, run = total * fraction, 0.0
    for i, length in enumerate(seg):
        if run + length >= target:
            t = 0 if length == 0 else (target - run) / length
            (a_lat, a_lng), (b_lat, b_lng) = coords[i], coords[i + 1]
            return a_lat + (b_lat - a_lat) * t, a_lng + (b_lng - a_lng) * t
        run += length
    return tuple(coords[-1])


def delay_reason(late_by: float, door_wait: float, method: str | None) -> str | None:
    if late_by <= 0:
        return None
    if door_wait > 0 and method != "contactless":
        return (f"Arrived on time; the handover took {math.ceil(door_wait)} min at the door while waiting for the "
                "delivery OTP.")
    return "The kitchen and the road took longer than our estimate."

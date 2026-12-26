"""Cities, distance and the ETA range.

ETA (locked formula): prep_minutes + haversine_km x 1.4 / 20 kmph x 60.
- haversine = straight-line distance on the globe;
- x 1.4 turns it into an approximate road distance (roads are not straight);
- 20 km/h is a realistic two-wheeler speed in Indian city traffic.
Shown as a range of about plus or minus 15% because a single number over-promises.
"""

from __future__ import annotations

import math

# City centres used when a user has no exact location (eval users start here).
CITY_CENTRES: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}
_CITY_ALIASES = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "delhi": "Delhi", "new delhi": "Delhi", "ncr": "Delhi",
    "hyderabad": "Hyderabad", "secunderabad": "Hyderabad",
    "chennai": "Chennai", "madras": "Chennai",
    "pune": "Pune", "poona": "Pune",
}

ROAD_FACTOR = 1.4
RIDER_SPEED_KMPH = 20.0
# D5 rain mode (services/rain.py): riders ride slower and safer in rain, so the promise is honestly longer. Never a fee.
RAIN_SPEED_KMPH = 14.0
ETA_SPREAD = 0.15


def normalize_city(value: str) -> str:
    key = " ".join(str(value).strip().lower().split())
    if key not in _CITY_ALIASES:
        raise ValueError(f"unknown city {value!r}; Twiggy serves: {', '.join(CITY_CENTRES)}")
    return _CITY_ALIASES[key]


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0088  # mean Earth radius, km
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def road_km(straight_km: float) -> float:
    return straight_km * ROAD_FACTOR


def travel_minutes(straight_km: float, raining: bool = False) -> float:
    return road_km(straight_km) / (RAIN_SPEED_KMPH if raining else RIDER_SPEED_KMPH) * 60


def eta_range(prep_minutes: float, straight_km: float, raining: bool = False) -> tuple[int, int]:
    mid = prep_minutes + travel_minutes(straight_km, raining)
    low = max(1, math.floor(mid * (1 - ETA_SPREAD)))
    high = max(low + 1, math.ceil(mid * (1 + ETA_SPREAD)))
    return low, high


def eta_label(low: int, high: int) -> str:
    return f"{low}-{high} min"

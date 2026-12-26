"""D5 rain mode: honest, longer delivery times when it rains. Never a fee.

Rain mode is on for a user when they said it is raining where they are (PUT /api/me/rain); that report lasts
RAIN_REPORT_HOURS. Live weather (WEATHER_LIVE=true: Open-Meteo, no key, cached per rounded location for 10 minutes)
only OFFERS it ("live weather says it is raining near you: turn on rain mode?"): the user decides, because only they
can see their street, and a mode they cannot switch off would be a decision taken for them. With weather off (the
default, and in every test) there is simply no offer.

When it is on, the locked ETA formula uses geo.RAIN_SPEED_KMPH (14 km/h instead of 20): riders ride slower and
safer, so every delivery time (search, menu, cart, preview, order, MCP) is honestly longer. Nothing else changes:
the bill has no rain fee (billing.NOT_CHARGED says so on every bill), and no guardrail depends on the weather.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta

from ..config import Settings
from ..db import utcnow
from ..models import User
from .weather import current_weather

RAIN_REPORT_HOURS = 3
_WEATHER_TTL_S = 10 * 60  # same as services/weather.py
_weather_cache: dict[tuple[float, float], tuple[float, bool | None]] = {}


def _weather_says(settings: Settings, lat: float, lng: float) -> bool | None:
    if not settings.weather_live:
        return None
    key = (round(lat, 1), round(lng, 1))  # about 10 km: one lookup serves a neighbourhood
    hit = _weather_cache.get(key)
    if hit and time.monotonic() - hit[0] < _WEATHER_TTL_S:
        return hit[1]
    w = current_weather(settings, lat, lng)
    said = None if w is None else bool(w.get("raining"))
    _weather_cache[key] = (time.monotonic(), said)
    return said


def status(settings: Settings, user: User) -> dict:
    """{"on": bool, "source": "you" | None, "until": datetime | None, "offer": bool}. offer = live weather says it
    is raining near the user and they have not turned rain mode on: the page asks, the user decides."""
    until = user.rain_until
    if until is not None and until > utcnow():
        return {"on": True, "source": "you", "until": until, "offer": False}
    return {"on": False, "source": None, "until": None, "offer": bool(_weather_says(settings, user.lat, user.lng))}


def raining(settings: Settings, user: User) -> bool:
    return status(settings, user)["on"]


def report(user: User, is_raining: bool) -> datetime | None:
    """The user says it is (or is no longer) raining where they are."""
    user.rain_until = utcnow() + timedelta(hours=RAIN_REPORT_HOURS) if is_raining else None
    return user.rain_until

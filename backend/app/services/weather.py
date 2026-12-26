"""Optional weather lookup (Open-Meteo, no key) for rainy_day suggestions.

Off by default (WEATHER_LIVE=false) so tests and offline runs never touch the network.
Any failure returns None: weather is a nice-to-have, never a reason to fail a search.
Fast on purpose: a 2.5 s timeout, and one answer per rounded location (about 10 km) is kept for 10 minutes (a
failure for 1 minute), so at most one search in ten minutes per neighbourhood ever waits for Open-Meteo.
"""

from __future__ import annotations

import threading
import time

import httpx

from ..config import Settings
from ..server_timing import external

# WMO weather codes that mean rain, drizzle or thunderstorm.
_RAIN_CODES = set(range(51, 68)) | set(range(80, 83)) | {95, 96, 99}
TIMEOUT_S = 2.5
TTL_S = 10 * 60
FAIL_TTL_S = 60
_cache: dict[tuple[float, float], tuple[float, dict | None]] = {}
_lock = threading.Lock()


def current_weather(settings: Settings, lat: float, lng: float) -> dict | None:
    if not settings.weather_live:
        return None
    key = (round(lat, 1), round(lng, 1))
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < (TTL_S if hit[1] is not None else FAIL_TTL_S):
        return dict(hit[1]) if hit[1] is not None else None
    found = _fetch(settings, lat, lng)
    with _lock:
        _cache[key] = (time.monotonic(), found)
    return dict(found) if found is not None else None


def _fetch(settings: Settings, lat: float, lng: float) -> dict | None:
    try:
        with external():
            resp = httpx.get(
                f"{settings.weather_base}/v1/forecast",
                params={"latitude": lat, "longitude": lng, "current": "precipitation,weather_code,temperature_2m"},
                timeout=TIMEOUT_S,
            )
        resp.raise_for_status()
        cur = resp.json().get("current", {})
        code = int(cur.get("weather_code", 0))
        return {
            "source": "open-meteo",
            "raining": code in _RAIN_CODES or float(cur.get("precipitation", 0) or 0) > 0,
            "temperature_c": cur.get("temperature_2m"),
            "weather_code": code,
        }
    except (httpx.HTTPError, ValueError, TypeError):
        return None

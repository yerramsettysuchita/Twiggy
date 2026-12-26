"""Optional weather lookup (Open-Meteo, no key) for rainy_day suggestions.

Off by default (WEATHER_LIVE=false) so tests and offline runs never touch the network.
Any failure returns None: weather is a nice-to-have, never a reason to fail a search.
"""

from __future__ import annotations

import httpx

from ..config import Settings

# WMO weather codes that mean rain, drizzle or thunderstorm.
_RAIN_CODES = set(range(51, 68)) | set(range(80, 83)) | {95, 96, 99}


def current_weather(settings: Settings, lat: float, lng: float) -> dict | None:
    if not settings.weather_live:
        return None
    try:
        resp = httpx.get(
            f"{settings.weather_base}/v1/forecast",
            params={"latitude": lat, "longitude": lng, "current": "precipitation,weather_code,temperature_2m"},
            timeout=3.0,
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

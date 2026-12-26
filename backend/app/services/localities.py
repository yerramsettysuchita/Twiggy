"""Restaurant localities (real-location batch): the area each restaurant's dataset coordinates fall in, named once by
scripts/geocode_restaurants.py (OpenStreetMap Nominatim, 1 request a second, never at runtime) and stored in
backend/data/restaurant_localities.json. Display only: no rule, distance, fee or ETA depends on it. A missing file
or an unnamed restaurant (12 of 120) gives None, and the page shows the city alone."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

FILE = Path(__file__).resolve().parents[2] / "data" / "restaurant_localities.json"
ATTRIBUTION = "© OpenStreetMap contributors"


@lru_cache(maxsize=1)
def _all() -> dict[str, str]:
    try:
        data = json.loads(FILE.read_text(encoding="utf-8")).get("restaurants", {})
    except (OSError, ValueError):
        return {}
    # "Ward 115 Balaji Nagar" -> "Balaji Nagar"; a bare "Ward 172" is no name at all (the page shows the city)
    names = {rid: re.sub(r"^Ward \d+\s*", "", p.get("locality") or "").strip() for rid, p in data.items()}
    return {rid: n for rid, n in names.items() if n}


def locality(restaurant_id: str) -> str | None:
    return _all().get(restaurant_id)

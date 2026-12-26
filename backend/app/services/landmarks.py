"""Preset delivery addresses: 5 well-known public places per city (backend/data/landmarks.json, geocoded once
by scripts/geocode_landmarks.py). Road routes from every restaurant to each are precomputed in routes.json, so
a user at a preset sees the rider on real roads; a custom pin gets a straight line labelled approximate."""

from __future__ import annotations

import json
from functools import lru_cache

from ..config import DATA_DIR

LANDMARKS_FILE = DATA_DIR / "landmarks.json"


@lru_cache
def _cities() -> dict[str, list[dict]]:
    try:
        return json.loads(LANDMARKS_FILE.read_text(encoding="utf-8")).get("cities", {})
    except (OSError, ValueError):  # the app works without the file: no presets, straight lines
        return {}


def presets(city: str | None = None) -> list[dict]:
    if city:
        return list(_cities().get(city, []))
    return [lm for items in _cities().values() for lm in items]


def get(landmark_id: str) -> dict | None:
    return next((lm for lm in presets() if lm["id"] == landmark_id.strip().upper()), None)

"""Market benchmark (Addendum 5): read-only, local file, never a network call.

backend/data/market_benchmark.json is produced OFFLINE (scripts/build_market_benchmark.py) or is a
"not collected" stub with a cited manual fallback. If the file is missing or broken, every feature
still works and simply shows no comparison. Every figure is labelled "approximate, ... <date>".
"""

from __future__ import annotations

import json
from functools import lru_cache

from ..config import DATA_DIR

BENCHMARK_FILE = DATA_DIR / "market_benchmark.json"


@lru_cache
def load() -> dict | None:
    try:
        return json.loads(BENCHMARK_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def typical_platform_fee() -> tuple[float, str] | None:
    """(Rs per order a typical app adds as a platform fee, label with date) or None if unknown."""
    data = load()
    if not data:
        return None
    if data.get("status") == "collected" and data.get("typical_platform_fee_inr"):
        return float(data["typical_platform_fee_inr"]), f"approximate, measured on {data['collected_on']}"
    fb = data.get("manual_fallback") or {}
    if fb.get("typical_platform_fee_inr"):
        return float(fb["typical_platform_fee_inr"]), fb.get("label", "approximate")
    return None


def market_line(lang: str = "en") -> str | None:
    fee = typical_platform_fee()
    if fee is None:
        return None
    amount, label = fee
    if lang == "hinglish":
        return f"Typical apps yahan lagbhag Rs {amount:.2f} platform fee jodte ({label}). Twiggy nahi jodta."
    return f"Typical apps would add about Rs {amount:.2f} platform fee here ({label}). Twiggy does not."

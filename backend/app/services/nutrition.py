"""Estimated nutrition per base dish, for calorie_smart and protein_forward discovery.

The dataset has NO nutrition data. Values come from backend/data/nutrition_estimates.json:
ranges per typical serving, each citing a published reference. They are NEVER used by a
safety guardrail. backend/data/nutrition_verification.json (scripts/enrich_nutrition.py)
traces each dish to an exact USDA item where one exists:
  - "Estimated": traced, and the source agrees with the range (within 10 %)
  - "Approximate": not traced, not looked up yet, or the source disagrees (its number is shown)
"""

from __future__ import annotations

import json
from functools import lru_cache

from ..config import DATA_DIR
from ..schemas import NutritionEstimate

NUTRITION_FILE = DATA_DIR / "nutrition_estimates.json"
VERIFICATION_FILE = DATA_DIR / "nutrition_verification.json"
_UNTRACED = {"status": "pending", "label": "Approximate", "verified": False}
_ITEM_KEYS = ("fdc_id", "description", "url", "kcal_per_100g", "protein_g_per_100g", "serving_grams",
              "source_kcal_per_serving", "source_protein_g_per_serving")


@lru_cache
def _load() -> dict[str, dict]:
    raw = json.loads(NUTRITION_FILE.read_text(encoding="utf-8"))
    sources = raw["sources"]
    checks = (json.loads(VERIFICATION_FILE.read_text(encoding="utf-8"))["dishes"]
              if VERIFICATION_FILE.exists() else {})
    out: dict[str, dict] = {}
    for base, e in raw["dishes"].items():
        src = sources[e["source"]]
        out[base] = {**e, "source_name": src["name"], "source_url": src["url"], "check": checks.get(base, _UNTRACED)}
    return out


def estimate(base_name: str) -> NutritionEstimate | None:
    e = _load().get(base_name)
    if e is None:
        return None
    c = e["check"]
    traced = "fdc_id" in c
    return NutritionEstimate(
        label="Estimated" if c.get("verified") else "Approximate", verified=bool(c.get("verified")),
        verification_status=c.get("status", "pending"),
        source_item={k: c[k] for k in _ITEM_KEYS if k in c} if traced else None,
        serving=e["serving"], kcal_low=e["kcal"][0], kcal_high=e["kcal"][1],
        protein_g_low=e["protein_g"][0], protein_g_high=e["protein_g"][1],
        source_name=e["source_name"], source_url=e["source_url"],
    )


def kcal_mid(base_name: str) -> float | None:
    e = _load().get(base_name)
    return None if e is None else sum(e["kcal"]) / 2


def protein_mid(base_name: str) -> float | None:
    e = _load().get(base_name)
    return None if e is None else sum(e["protein_g"]) / 2


def all_base_names() -> set[str]:
    return set(_load())

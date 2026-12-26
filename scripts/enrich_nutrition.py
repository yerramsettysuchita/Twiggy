"""Nutrition enrichment and verification: trace each base dish to an exact USDA FoodData Central item.

Why: backend/data/nutrition_estimates.json holds hand-built ranges that cite a table but not
an exact item. This script looks each dish up in USDA FNDDS (survey foods, values per 100 g),
accepts an item ONLY if its description really is that dish (curated `must` words, no proxies
like "chicken curry" for Chettinad Chicken), and records the item, per-100 g values and the
per-serving numbers. It writes backend/data/nutrition_verification.json; the app merges it:

  traced and the source agrees with our range (within 10 %)  -> label "Estimated", verified true
  traced but the source disagrees                             -> label "Approximate", verified false,
                                                                 with the source's number shown
  not traced (no exact item, or not looked up yet)            -> label "Approximate", verified false

Resumable: results are cached in the output file, and the run stops cleanly at the API rate
limit (DEMO_KEY allows about 30 requests an hour). Re-run later, or set USDA_FDC_API_KEY (free from
https://fdc.nal.usda.gov/api-key-signup) to finish in one go. Only dish names are sent.

Run from the repo root:
    backend/.venv/Scripts/python scripts/enrich_nutrition.py
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import date
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
EST = ROOT / "backend" / "data" / "nutrition_estimates.json"
OUT = ROOT / "backend" / "data" / "nutrition_verification.json"
API = "https://api.nal.usda.gov/fdc/v1/foods/search"
TOLERANCE = 0.10

# dish -> (FNDDS query, words that must ALL appear in the item description). None = no exact
# FNDDS food exists for this dish, so it cannot be traced there (stays "Approximate").
MAPPING: dict[str, tuple[str, list[str]] | None] = {
    "Masala Dosa": ("dosa with filling", ["dosa", "filling"]),
    "Mysore Masala Dosa": ("dosa with filling", ["dosa", "filling"]),
    "Idli Sambar": ("idli sambar", ["idli", "sambar"]),  # plain idli is not the dish
    "Medu Vada": ("vada", ["vada"]),
    "Rava Upma": ("upma", ["upma"]),
    "Aloo Paratha": ("paratha potato", ["paratha", "potato"]),  # plain paratha is not the dish
    "Butter Chicken": ("butter chicken", ["butter chicken"]),
    "Hyderabadi Chicken Biryani": ("biryani chicken", ["biryani", "chicken"]),
    "Mutton Biryani": ("biryani lamb", ["biryani"]),
    "Egg Biryani": ("biryani egg", ["biryani", "egg"]),
    "Veg Dum Biryani": ("biryani vegetable", ["biryani", "vegetable"]),
    "Paneer Biryani": ("biryani paneer", ["biryani", "paneer"]),
    "Dal Makhani": ("dal makhani", ["dal"]),
    "Chole Bhature": ("chole", ["chole"]),
    "Pav Bhaji": ("pav bhaji", ["pav bhaji"]),
    "Vada Pav": ("vada pav", ["vada pav"]),
    "Gulab Jamun": ("gulab jamun", ["gulab jamun"]),
    "Rasmalai": ("rasmalai", ["rasmalai"]),
    "Paneer Butter Masala": ("paneer butter masala", ["paneer"]),
    "Kadai Paneer": ("kadai paneer", ["paneer"]),
    "Chocolate Brownie": ("brownie chocolate", ["brownie"]),
    "Egg Fried Rice": ("fried rice egg", ["fried rice"]),
    "Schezwan Fried Rice": ("fried rice meatless", ["fried rice"]),
    "Kung Pao Chicken": ("kung pao chicken", ["kung pao", "chicken"]),
    "Jeera Rice": None, "Lemon Rice": None, "Millet Khichdi": None, "Bhel Puri": None, "Pani Puri": None,
    "Dabeli": None, "Sprouts Chaat": None, "Peanut Chikki": None, "Fruit Custard": None,
    "Chettinad Chicken": None, "Rogan Josh": None, "Crab Masala": None, "Prawn Curry": None, "Fish Fry": None,
    "Chicken Kathi Roll": None, "Chilli Paneer": None, "Veg Manchurian": None, "Veg Hakka Noodles": None,
    "Grilled Chicken Bowl": None, "Quinoa Salad": None, "Paneer Tikka Salad": None, "Veg Thali (Coastal)": None,
}


def grams(serving: str) -> float | None:
    m = re.search(r"~\s*(\d+)\s*g", serving)
    return float(m.group(1)) if m else None


def nutrient(food: dict, name: str) -> float | None:
    for n in food.get("foodNutrients", []):
        if n.get("nutrientName") == name and n.get("unitName", "").upper() in ("KCAL", "G"):
            return float(n["value"])
    return None


def judge(est: dict, food: dict) -> dict:
    g = grams(est["serving"])
    kcal100, prot100 = nutrient(food, "Energy"), nutrient(food, "Protein")
    rec = {"fdc_id": food["fdcId"], "description": food["description"], "data_type": food.get("dataType"),
           "kcal_per_100g": kcal100, "protein_g_per_100g": prot100, "serving_grams": g,
           "url": f"https://fdc.nal.usda.gov/food-details/{food['fdcId']}/nutrients"}
    if g is None or kcal100 is None:
        return {**rec, "status": "traced_no_serving", "label": "Approximate", "verified": False}
    kcal = round(kcal100 * g / 100)
    prot = round((prot100 or 0) * g / 100, 1)
    lo, hi = est["kcal"]
    agrees = lo * (1 - TOLERANCE) <= kcal <= hi * (1 + TOLERANCE)
    return {**rec, "source_kcal_per_serving": kcal, "source_protein_g_per_serving": prot,
            "status": "verified" if agrees else "disagrees", "label": "Estimated" if agrees else "Approximate",
            "verified": agrees}


def main() -> int:
    est = json.loads(EST.read_text(encoding="utf-8"))["dishes"]
    out = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"dishes": {}}
    done = out["dishes"]
    key = os.environ.get("USDA_FDC_API_KEY") or "DEMO_KEY"
    missing = set(est) - set(MAPPING)
    if missing:
        print("No mapping for:", sorted(missing))
        return 1
    stopped = False
    for dish, m in MAPPING.items():
        prev = done.get(dish)
        if prev and prev["status"] != "pending":
            # keep a cached trace only if it still passes today's (possibly stricter) match rule
            still_ok = m is None or "description" not in prev or all(
                w in prev["description"].lower() for w in m[1])
            if still_ok and not (m is not None and prev["status"] == "no_exact_item" and "query" in prev
                                 and prev["query"] != m[0]):
                continue
        if m is None:
            done[dish] = {"status": "no_exact_item", "label": "Approximate", "verified": False,
                          "note": "USDA FNDDS has no exact food for this dish; the range is a recipe-based estimate."}
            continue
        if stopped:
            done[dish] = {"status": "pending", "label": "Approximate", "verified": False,
                          "note": "Not looked up yet (rate limit); re-run scripts/enrich_nutrition.py."}
            continue
        query, must = m
        r = httpx.post(API, params={"api_key": key}, timeout=30,
                       json={"query": query, "dataType": ["Survey (FNDDS)"], "pageSize": 10})
        if r.status_code == 429:
            print("Rate limit reached; stopping. Re-run later to continue.")
            stopped = True
            done[dish] = {"status": "pending", "label": "Approximate", "verified": False,
                          "note": "Not looked up yet (rate limit); re-run scripts/enrich_nutrition.py."}
            continue
        r.raise_for_status()
        food = next((f for f in r.json().get("foods", [])
                     if all(w in f["description"].lower() for w in must)), None)
        if food is None:
            done[dish] = {"status": "no_exact_item", "label": "Approximate", "verified": False, "query": query,
                          "note": "No FNDDS item matched this dish exactly; the range is a recipe-based estimate."}
        else:
            done[dish] = {**judge(est[dish], food), "query": query}
        d = done[dish]
        print(f"{dish:28} {d['status']:16} {d.get('description', '')[:40]:40} "
              f"{d.get('source_kcal_per_serving', '')} vs {est[dish]['kcal']}")
    est_sources = json.loads(EST.read_text(encoding="utf-8"))["sources"]
    for dish, d in done.items():  # Addendum 6: every entry states its source, match quality and basis
        traced = "fdc_id" in d
        d["match_quality"] = "exact_item" if traced else "none"
        d["basis"] = ("USDA FNDDS item " + str(d["fdc_id"]) if traced else
                      "recipe components: " + est_sources[est[dish]["source"]]["name"])
    out.update({
        "about": "Per-dish trace of nutrition_estimates.json to an exact USDA FNDDS item. Written by "
                 "scripts/enrich_nutrition.py; do not edit by hand.",
        "source": {"name": "USDA FoodData Central, FNDDS (Survey) foods, values per 100 g",
                   "url": "https://fdc.nal.usda.gov/"},
        "rule": f"verified = an exact item exists AND its per-serving kcal is within {int(TOLERANCE * 100)} % of "
                "our range. Everything else is labelled Approximate.",
        "checked_on": date.today().isoformat(),
    })
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    counts: dict[str, int] = {}
    for d in done.values():
        counts[d["status"]] = counts.get(d["status"], 0) + 1
    print("\nSummary:", counts, f"(total {len(done)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

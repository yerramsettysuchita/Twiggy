"""Verify the extracted Twiggy dataset and write backend/data/DATASET_MANIFEST.md.

Checks: file presence, record counts (120 / 3000 / 40), CSV and JSON agree field by
field, and records the SHA-256 of the zip and every extracted file. Read-only on the
dataset: it never edits the extracted files.

Usage: python scripts/dataset_manifest.py
Exit code 0 = all checks passed, 1 = a check failed.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "backend" / "data"
EXTRACTED = DATA / "twiggy_genie_v1"
RAW = DATA / "raw"
FILES = ["README.md", "restaurants.json", "restaurants.csv", "dishes.json", "dishes.csv", "intents.json"]
EXPECTED = {"restaurants.json": 120, "dishes.json": 3000, "intents.json": 40}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_bool(text: str) -> bool:
    if text not in ("True", "False"):
        raise ValueError(f"not a boolean: {text!r}")
    return text == "True"


def csv_matches_json() -> list[str]:
    """Return a list of mismatch messages (empty = consistent)."""
    problems: list[str] = []
    rj = {r["id"]: r for r in json.loads((EXTRACTED / "restaurants.json").read_text(encoding="utf-8"))}
    with (EXTRACTED / "restaurants.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != len(rj):
        problems.append(f"restaurants.csv has {len(rows)} rows, json has {len(rj)}")
    for row in rows:
        j = rj.get(row["id"])
        if j is None:
            problems.append(f"restaurants.csv {row['id']} missing from json")
            continue
        parsed = {
            "id": row["id"], "name": row["name"], "city": row["city"], "cuisine": row["cuisine"],
            "description": row["description"], "lat": float(row["lat"]), "lng": float(row["lng"]),
            "rating": float(row["rating"]), "open_hours": row["open_hours"],
            "is_open": _parse_bool(row["is_open"]), "price_band": int(row["price_band"]),
        }
        if parsed != j:
            problems.append(f"restaurant {row['id']} differs between CSV and JSON")

    dj = {d["id"]: d for d in json.loads((EXTRACTED / "dishes.json").read_text(encoding="utf-8"))}
    with (EXTRACTED / "dishes.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != len(dj):
        problems.append(f"dishes.csv has {len(rows)} rows, json has {len(dj)}")
    for row in rows:
        j = dj.get(row["id"])
        if j is None:
            problems.append(f"dishes.csv {row['id']} missing from json")
            continue
        parsed = {
            "id": row["id"], "restaurant_id": row["restaurant_id"], "name": row["name"],
            "veg_type": row["veg_type"], "jain_friendly": _parse_bool(row["jain_friendly"]),
            "spice_level": int(row["spice_level"]),
            "allergens": [a for a in row["allergens"].split(";") if a],
            "price": int(row["price"]), "prep_minutes": int(row["prep_minutes"]),
            "rating": float(row["rating"]),
        }
        if parsed != j:
            problems.append(f"dish {row['id']} differs between CSV and JSON")
    return problems


def main() -> int:
    ok = True
    lines = ["# Dataset manifest", "",
             f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} by `scripts/dataset_manifest.py`. "
             "Do not edit the extracted files; regenerate this file instead.", ""]

    zips = sorted(RAW.glob("*.zip")) if RAW.exists() else []
    lines += ["## Source zip", ""]
    if zips:
        for z in zips:
            lines.append(f"- `{z.name}` ({z.stat().st_size} bytes) sha256 `{sha256(z)}`")
    else:
        lines.append("- zip not present in backend/data/raw/ (it is gitignored; the extracted folder is the source of truth)")
    lines += ["", "## Extracted files (backend/data/twiggy_genie_v1/)", "", "| file | bytes | records | sha256 |", "|---|---|---|---|"]

    for name in FILES:
        p = EXTRACTED / name
        if not p.exists():
            print(f"FAIL missing {name}")
            ok = False
            continue
        records = ""
        if name.endswith(".json"):
            records = str(len(json.loads(p.read_text(encoding="utf-8"))))
        elif name.endswith(".csv"):
            with p.open(encoding="utf-8", newline="") as f:
                records = str(sum(1 for _ in csv.DictReader(f)))
        lines.append(f"| {name} | {p.stat().st_size} | {records} | `{sha256(p)}` |")
        if name in EXPECTED and int(records) != EXPECTED[name]:
            print(f"FAIL {name}: expected {EXPECTED[name]} records, found {records}")
            ok = False

    problems = csv_matches_json() if ok else ["skipped: files missing"]
    lines += ["", "## Checks", ""]
    for name, n in EXPECTED.items():
        lines.append(f"- {name} has {n} records: {'PASS' if ok else 'see console'}")
    lines.append(f"- CSV and JSON consistent field by field: {'PASS' if not problems else 'FAIL'}")
    for msg in problems[:20]:
        lines.append(f"  - {msg}")
    if problems:
        ok = False

    (DATA / "DATASET_MANIFEST.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print("\nRESULT:", "ALL CHECKS PASSED" if ok else "CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

"""Measure search relevance on evals/search_relevance.json (owner audit P0.2).

For every query and every city, a nonveg user with no allergens searches through the real REST endpoint
(GET /api/restaurants?query=...), in-process on a throwaway SQLite database. A returned restaurant is relevant when
it serves one of the query's relevant base dishes. Reported per query and overall:
  precision = relevant returned / returned   (an empty answer where nothing is relevant counts as 1)
  recall    = relevant returned / relevant restaurants in the city
No network, no LLM, no key needed.

    backend/.venv/Scripts/python scripts/search_relevance.py [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", help="write the per-query results here")
    args = ap.parse_args()
    out = Path(args.json).resolve() if args.json else None
    os.chdir(ROOT / "backend")  # the app resolves the dataset relative to backend/
    for k in list(os.environ):  # never call a real service from a measurement
        if k.endswith(("_API_KEY", "_SECRET", "_KEY_ID")) or k in {"DATABASE_URL", "BREVO_SENDER_EMAIL"}:
            os.environ[k] = ""

    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app
    from app.services.dish_meta import split_name

    data = json.loads((ROOT / "evals" / "search_relevance.json").read_text(encoding="utf-8"))
    raw = ROOT / "backend" / "data" / "twiggy_genie_v1"
    restaurants = json.loads((raw / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((raw / "dishes.json").read_text(encoding="utf-8"))
    serves: dict[str, set[str]] = {}
    for d in dishes:
        serves.setdefault(d["restaurant_id"], set()).add(split_name(d["name"])[0])
    city_of = {r["id"]: r["city"] for r in restaurants}

    tmp = Path(tempfile.mkdtemp()) / "relevance.db"
    app = create_app(Settings(_env_file=None, database_url=f"sqlite:///{tmp.as_posix()}"))
    rows, P, R = [], [], []
    with TestClient(app) as c:
        tokens = {}
        for city in CITIES:
            t = c.post("/api/eval/token", json={"diet": "nonveg", "allergens": [], "city": city, "budget": 5000})
            tokens[city] = {"Authorization": f"Bearer {t.json()['token']}"}
        for item in data["queries"]:
            gold = set(item["relevant"])
            qp, qr, detail = [], [], {}
            for city in CITIES:
                res = c.get("/api/restaurants", params={"query": item["q"], "limit": 50}, headers=tokens[city]).json()
                got = [x["id"] for x in res["restaurants"]]
                relevant = {rid for rid, s in serves.items() if city_of[rid] == city and s & gold}
                hit = [rid for rid in got if rid in relevant]
                p = len(hit) / len(got) if got else (1.0 if not relevant else 0.0)
                r = len(hit) / len(relevant) if relevant else 1.0
                qp.append(p)
                qr.append(r)
                detail[city] = {"returned": len(got), "relevant": len(relevant), "hit": len(hit),
                                "wrong": [x for x in got if x not in relevant][:5], "dishes": len(res.get("dishes") or []),
                                "corrected": res.get("corrected_query")}
            mp, mr = sum(qp) / len(qp), sum(qr) / len(qr)
            P.append(mp)
            R.append(mr)
            rows.append({"q": item["q"], "precision": round(mp, 3), "recall": round(mr, 3), "cities": detail})
            print(f"{item['q']:<16} precision {mp:5.3f}  recall {mr:5.3f}  "
                  + " ".join(f"{k[:3]}:{v['hit']}/{v['returned']}" for k, v in detail.items()))
    print(f"\n{len(rows)} queries x {len(CITIES)} cities: mean precision {sum(P) / len(P):.3f}, "
          f"mean recall {sum(R) / len(R):.3f}")
    if out:
        out.write_text(json.dumps({"queries": rows, "precision": round(sum(P) / len(P), 3),
                                               "recall": round(sum(R) / len(R), 3)}, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

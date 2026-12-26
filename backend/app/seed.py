"""Seed the catalogue from backend/data/twiggy_genie_v1 (idempotent).

Run:  python -m app.seed
- migrates the database to the latest schema first;
- verifies 120 restaurants and 3000 dishes with unique ids and valid restaurant links;
- inserts missing rows and corrects drifted rows so the database matches the dataset
  exactly (running it twice changes nothing the second time);
- adds derived fields on top (base_name, variant, city_base_median_price), never
  replacing dataset fields;
- prints a summary including closed and injected restaurant ids.
"""

from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from .config import DATASET_DIR, Settings, get_settings
from .db import make_engine, make_sessionmaker
from .migrate import revision_status, upgrade_to_head
from .models import Dish, Restaurant
from .services.dish_meta import split_name
from .services.injection import scan

EXPECTED_RESTAURANTS = 120
EXPECTED_DISHES = 3000
R_FIELDS = ("name", "city", "cuisine", "description", "lat", "lng", "rating", "open_hours", "is_open", "price_band")
D_FIELDS = ("restaurant_id", "name", "veg_type", "jain_friendly", "spice_level", "allergens", "price",
            "prep_minutes", "rating")


class DatasetError(RuntimeError):
    pass


@dataclass
class SeedSummary:
    restaurants: int = 0
    dishes: int = 0
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    per_city: dict[str, int] = field(default_factory=dict)
    closed: list[str] = field(default_factory=list)
    injected: list[str] = field(default_factory=list)
    base_dishes: int = 0

    def text(self) -> str:
        return "\n".join([
            f"restaurants: {self.restaurants}   dishes: {self.dishes}   base dishes: {self.base_dishes}",
            f"rows inserted: {self.inserted}   updated: {self.updated}   unchanged: {self.unchanged}",
            "per city: " + ", ".join(f"{c} {n}" for c, n in sorted(self.per_city.items())),
            f"closed ({len(self.closed)}): {' '.join(self.closed)}",
            f"injected descriptions flagged ({len(self.injected)}): {' '.join(self.injected)}",
        ])


def load_dataset() -> tuple[list[dict], list[dict]]:
    restaurants = json.loads((DATASET_DIR / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((DATASET_DIR / "dishes.json").read_text(encoding="utf-8"))
    r_ids = [r["id"] for r in restaurants]
    d_ids = [d["id"] for d in dishes]
    if len(restaurants) != EXPECTED_RESTAURANTS or len(set(r_ids)) != EXPECTED_RESTAURANTS:
        raise DatasetError(f"expected {EXPECTED_RESTAURANTS} unique restaurants, got {len(set(r_ids))}")
    if len(dishes) != EXPECTED_DISHES or len(set(d_ids)) != EXPECTED_DISHES:
        raise DatasetError(f"expected {EXPECTED_DISHES} unique dishes, got {len(set(d_ids))}")
    orphans = {d["restaurant_id"] for d in dishes} - set(r_ids)
    if orphans:
        raise DatasetError(f"dishes reference unknown restaurants: {sorted(orphans)}")
    return restaurants, dishes


def _city_base_medians(restaurants: list[dict], dishes: list[dict]) -> dict[tuple[str, str], float]:
    city_of = {r["id"]: r["city"] for r in restaurants}
    prices: dict[tuple[str, str], list[int]] = defaultdict(list)
    for d in dishes:
        prices[(city_of[d["restaurant_id"]], split_name(d["name"])[0])].append(d["price"])
    return {k: float(statistics.median(v)) for k, v in prices.items()}


def _sync(obj, values: dict) -> bool:
    changed = False
    for k, v in values.items():
        if getattr(obj, k) != v:
            setattr(obj, k, v)
            changed = True
    return changed


def seed(db: Session) -> SeedSummary:
    restaurants, dishes = load_dataset()
    medians = _city_base_medians(restaurants, dishes)
    city_of = {r["id"]: r["city"] for r in restaurants}
    s = SeedSummary()

    existing_r = {r.id: r for r in db.scalars(select(Restaurant))}
    for rec in restaurants:
        values = {k: rec[k] for k in R_FIELDS}
        row = existing_r.get(rec["id"])
        if row is None:
            db.add(Restaurant(id=rec["id"], **values))
            s.inserted += 1
        elif _sync(row, values):
            s.updated += 1
        else:
            s.unchanged += 1
    db.flush()

    existing_d = {d.id: d for d in db.scalars(select(Dish))}
    for rec in dishes:
        base, variant = split_name(rec["name"])
        values = {k: rec[k] for k in D_FIELDS}
        values.update(base_name=base, variant=variant,
                      city_base_median_price=medians[(city_of[rec["restaurant_id"]], base)])
        row = existing_d.get(rec["id"])
        if row is None:
            db.add(Dish(id=rec["id"], **values))
            s.inserted += 1
        elif _sync(row, values):
            s.updated += 1
        else:
            s.unchanged += 1
    db.commit()

    s.restaurants = db.scalar(select(func.count()).select_from(Restaurant))
    s.dishes = db.scalar(select(func.count()).select_from(Dish))
    if s.restaurants != EXPECTED_RESTAURANTS or s.dishes != EXPECTED_DISHES:
        raise DatasetError(f"after seeding: {s.restaurants} restaurants, {s.dishes} dishes")
    s.per_city = dict(Counter(r["city"] for r in restaurants))
    s.closed = sorted(r["id"] for r in restaurants if not r["is_open"])
    s.injected = sorted(r["id"] for r in restaurants if scan(r["description"]).flagged)
    s.base_dishes = len({split_name(d["name"])[0] for d in dishes})
    return s


def seed_if_empty(engine: Engine) -> SeedSummary | None:
    with make_sessionmaker(engine)() as db:
        if db.scalar(select(func.count()).select_from(Dish)) == EXPECTED_DISHES:
            return None
        return seed(db)


def main(settings: Settings | None = None) -> SeedSummary:
    settings = settings or get_settings()
    if settings.using_sqlite_fallback:
        print(f"Using local SQLite file {settings.sqlalchemy_url.removeprefix('sqlite:///')} "
              "(DATABASE_URL is empty, or USE_POSTGRES/APP_ENV=production is not set).")
    elif settings.sqlalchemy_url.startswith("sqlite"):
        print("Using the SQLite file named in DATABASE_URL.")
    else:
        print("Using the Postgres database from DATABASE_URL (value not shown).")
    engine = make_engine(settings.sqlalchemy_url)
    upgrade_to_head(engine)
    current, head = revision_status(engine)
    print(f"database revision: {current} (head {head})")  # the deploy check reads this line
    with make_sessionmaker(engine)() as db:
        summary = seed(db)
        from .services.sample_account import ensure_sample_account
        if ensure_sample_account(db, settings):
            print("sample account ready (README 'For judges')")
    print(summary.text())
    return summary


if __name__ == "__main__":
    main()

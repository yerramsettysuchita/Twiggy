"""In-memory catalogue: the 120 restaurants and 3000 dishes, loaded once per database and reused by every search.

Why: the catalogue is static data. It changes only when the database is seeded, yet every search used to load a
whole city (20 restaurants, 500 dishes) from Postgres and build ORM objects for it, twice (search_restaurants and
then search_view). On Render's small CPU that was most of a search's time. Now the first read loads everything once
(about 3000 rows), and later reads are dictionary lookups.

Rules that keep it correct:
- Read only. The cached objects are detached from any session and are never changed or added to a session. Cart,
  preview and order code still read dishes and restaurants from the database, so a guardrail never depends on it.
- Invalidated by any ORM write to a restaurant or a dish (a session flush or commit that touches one, which is what
  the seed and the tests do), and by a restart. Nothing in the app writes the catalogue with raw SQL.
- One snapshot per engine (weak reference), so tests that each use their own SQLite file never share a catalogue.
"""

from __future__ import annotations

import threading
import weakref
from dataclasses import dataclass, field

from sqlalchemy import Engine, event, select
from sqlalchemy.orm import Session, selectinload

from ..models import Dish, Restaurant


@dataclass
class Snapshot:
    restaurants: dict[str, Restaurant]            # R001 -> restaurant (dishes loaded, in dataset order)
    by_city: dict[str, list[Restaurant]] = field(default_factory=dict)  # sorted by id
    dishes: dict[str, Dish] = field(default_factory=dict)


_snapshots: "weakref.WeakKeyDictionary[Engine, Snapshot]" = weakref.WeakKeyDictionary()
_lock = threading.Lock()


def _engine_of(db: Session) -> Engine:
    bind = db.get_bind()
    return getattr(bind, "engine", bind)  # a Connection has .engine; an Engine is its own


def _load(engine: Engine) -> Snapshot:
    with Session(engine, expire_on_commit=False) as s:
        rows = s.scalars(select(Restaurant).options(selectinload(Restaurant.dishes)).order_by(Restaurant.id)).all()
        for r in rows:
            for d in r.dishes:
                _ = d.restaurant  # resolve the back reference from the identity map (no query) while attached
        s.expunge_all()
    snap = Snapshot(restaurants={r.id: r for r in rows})
    for r in rows:
        snap.by_city.setdefault(r.city, []).append(r)
        for d in r.dishes:
            snap.dishes[d.id] = d
    return snap


def snapshot(db: Session) -> Snapshot:
    engine = _engine_of(db)
    snap = _snapshots.get(engine)
    if snap is None:
        with _lock:  # one loader at a time; the others wait and reuse its result
            snap = _snapshots.get(engine)
            if snap is None:
                snap = _load(engine)
                _snapshots[engine] = snap
    return snap


def city(db: Session, name: str) -> list[Restaurant]:
    return snapshot(db).by_city.get(name, [])


def restaurant(db: Session, rid: str) -> Restaurant | None:
    return snapshot(db).restaurants.get(rid)


def invalidate(engine: Engine | None = None) -> None:
    with _lock:
        if engine is None:
            _snapshots.clear()
        else:
            _snapshots.pop(engine, None)


def _touches_catalogue(session: Session) -> bool:
    return any(isinstance(o, (Restaurant, Dish)) for o in (*session.new, *session.dirty, *session.deleted))


@event.listens_for(Session, "after_flush")
def _after_flush(session: Session, _ctx) -> None:
    if _touches_catalogue(session):
        session.info["catalogue_changed"] = True
        invalidate(_engine_of(session))


@event.listens_for(Session, "after_commit")
def _after_commit(session: Session) -> None:
    # Again after the commit, so a snapshot rebuilt between the flush and the commit (old rows) is dropped too.
    if session.info.pop("catalogue_changed", False):
        invalidate(_engine_of(session))

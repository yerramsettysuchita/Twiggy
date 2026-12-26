"""Seed, migrations, dataset integrity, nutrition estimates and env handling."""

import hashlib
import json
import re
import subprocess
import sys

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from app.config import DATA_DIR, DATASET_DIR, REPO_ROOT
from app.db import Base
from app.models import Dish, Restaurant
from app.seed import seed
from app.services import nutrition
from app.services.dish_meta import CATEGORY

CLOSED = ["R013", "R026", "R039", "R052", "R065", "R078", "R091", "R104", "R117"]


def test_seeded_counts_and_closed(client, db):
    assert db.query(Restaurant).count() == 120 and db.query(Dish).count() == 3000
    assert sorted(r.id for r in db.query(Restaurant).filter(Restaurant.is_open.is_(False))) == CLOSED
    assert db.get(Dish, "D0001").name == "Mysore Masala Dosa" and db.get(Dish, "D0001").price == 343


def test_seed_is_idempotent(client, db):
    s = seed(db)
    assert (s.inserted, s.updated, s.unchanged) == (0, 0, 3120)
    assert s.closed == CLOSED and len(s.injected) == 8 and s.base_dishes == 46


def test_seed_restores_drifted_rows(client, db):
    d = db.get(Dish, "D0001")
    d.price = 1
    db.commit()
    assert seed(db).updated == 1
    assert db.get(Dish, "D0001").price == 343


def test_migrations_match_models(app, client):
    with app.state.engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []


def test_dataset_files_unchanged_since_manifest():
    manifest = (DATA_DIR / "DATASET_MANIFEST.md").read_text(encoding="utf-8")
    for name, digest in re.findall(r"\| (\S+\.(?:json|csv|md)) \| \d+ \| \d* \| `([0-9a-f]{64})` \|", manifest):
        assert hashlib.sha256((DATASET_DIR / name).read_bytes()).hexdigest() == digest, name


def test_every_base_dish_has_a_category_and_a_sourced_nutrition_estimate(db):
    bases = {b for (b,) in db.query(Dish.base_name).distinct()}
    assert len(bases) == 46
    assert bases <= set(CATEGORY)
    assert bases == nutrition.all_base_names()
    raw = json.loads((DATA_DIR / "nutrition_estimates.json").read_text(encoding="utf-8"))
    for base in bases:
        e = nutrition.estimate(base)
        assert e.source_url.startswith("https://") and e.source_name
        assert 0 < e.kcal_low < e.kcal_high and 0 < e.protein_g_low < e.protein_g_high
        assert "verified" in raw["dishes"][base]
        # Addendum 4: "Estimated" only if traced to an exact item that agrees; everything else "Approximate"
        if e.label == "Estimated":
            assert e.verified and e.verification_status == "verified" and e.source_item["fdc_id"]
        else:
            assert not e.verified and e.verification_status in ("disagrees", "no_exact_item", "pending")
        if e.verification_status == "disagrees":
            assert e.source_item["source_kcal_per_serving"]  # the source's own number is shown


def test_nutrition_verification_covers_every_dish():
    checks = json.loads((DATA_DIR / "nutrition_verification.json").read_text(encoding="utf-8"))["dishes"]
    assert set(checks) == nutrition.all_base_names()
    for dish, c in checks.items():
        assert c["label"] == ("Estimated" if c["verified"] else "Approximate"), dish
        if "fdc_id" in c:
            assert c["url"].startswith("https://fdc.nal.usda.gov/"), dish


def test_health_reports_features_without_secrets(client, settings):
    body = client.get("/api/health").json()
    assert body["restaurants"] == 120 and body["dishes"] == 3000
    assert body["features"]["llm"].startswith("disabled")
    dialect = settings.sqlalchemy_url.split(":", 1)[0].split("+", 1)[0]  # sqlite, or postgresql under USE_POSTGRES=1
    assert body["features"]["database"].startswith(dialect)
    assert "@" not in str(body) and "password" not in str(body).lower()  # never a connection string


def test_check_env_never_prints_values():
    secret = "sk-test-should-never-appear-123"
    env = {"PATH": "", "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", ""),
           "GROQ_API_KEY": secret, "PEXELS_API_KEY": ""}
    out = subprocess.run([sys.executable, str(REPO_ROOT / "scripts" / "check_env.py")],
                         capture_output=True, text=True, env=env, check=True).stdout
    assert secret not in out
    assert re.search(r"GROQ_API_KEY\s+SET", out) and re.search(r"PEXELS_API_KEY\s+MISSING", out)


def test_migrations_down_and_up_keep_existing_orders(tmp_path):
    """Day 3 regression: migration 0003 failed on a SQLite database that already had orders (batch mode
    rebuilds tables, and foreign keys blocked the drop). Down to 0002 and back up, with real orders in it."""
    from fastapi.testclient import TestClient
    from sqlalchemy import text

    from app.config import Settings
    from app.main import create_app
    from app.migrate import downgrade_to, upgrade_to_head

    app = create_app(Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 'm.db').as_posix()}"))
    with TestClient(app) as c:
        h = {"Authorization": f"Bearer {c.post('/api/eval/token', json={'diet': 'veg', 'city': 'Bengaluru', 'budget': 5000}).json()['token']}"}
        c.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})
        cid = c.post("/api/orders/preview", headers=h, json={}).json()["confirmation_id"]
        oid = c.post("/api/orders", headers=h, json={"confirmation_id": cid}).json()["order_id"]
        engine = app.state.engine
        downgrade_to(engine, "0002")
        upgrade_to_head(engine)
        with engine.connect() as conn:
            assert conn.execute(text("select confirmation_id from orders where id = :o"), {"o": oid}).scalar() == cid
            assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        assert c.get(f"/api/orders/{oid}", headers=h).json()["status"] == "PLACED"


def test_start_up_log_reports_the_database_revision(tmp_path):
    """The container's start-up log prints "database revision: X (head Y)" (app/seed.py), the only way to read the
    production revision on Render's free plan, which has no shell. Before the upgrade the database has no revision;
    after it, the database is at the newest migration in the code."""
    from sqlalchemy import create_engine

    from app.migrate import revision_status, upgrade_to_head

    engine = create_engine(f"sqlite:///{(tmp_path / 'rev.db').as_posix()}")
    current, head = revision_status(engine)
    assert current is None and head == "0015"
    upgrade_to_head(engine)
    assert revision_status(engine) == ("0015", "0015")
    engine.dispose()


def test_ping_keeps_the_service_awake_without_the_database(app, client):
    """GET /api/ping is the keep-alive for an outside cron (docs/DEPLOY.md): it must answer even when no database
    session can be opened (by a route or a middleware), so pinging it never wakes Neon. /api/health reads it."""
    real = app.state.SessionLocal

    def no_database(*args, **kwargs):
        raise AssertionError("ping must not open a database session")

    app.state.SessionLocal = no_database
    try:
        r = client.get("/api/ping")
        assert r.status_code == 200 and r.json() == {"status": "ok"}
    finally:
        app.state.SessionLocal = real

"""Shared fixtures.

Every environment key is blanked BEFORE the app is imported, so the suite proves the
app works with all keys empty, whatever is set on the developer's machine. The database
is a throwaway SQLite file, migrated and seeded once per test session through the real
app startup (lifespan), exactly like production.

Postgres mode (USE_POSTGRES=1): the same suite runs against TEST_DATABASE_URL (from the
environment or backend/.env / repo .env), never against DATABASE_URL. The URL must point to
a different host or database than DATABASE_URL (a separate Neon branch, or a local
container), because the run wipes the test database's public schema first.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from urllib.parse import urlsplit


def _dotenv(name: str) -> str:
    """A value from the environment, else from a .env file; never printed."""
    if os.environ.get(name):
        return os.environ[name]
    root = Path(__file__).resolve().parents[2]
    for env_file in (root / "backend" / ".env", root / ".env"):
        if env_file.exists():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                key, sep, value = line.partition("=")
                if sep and key.strip() == name and value.strip():
                    return value.strip().strip('"').strip("'")
    return ""


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


PG_TEST_URL = ""
if os.environ.get("USE_POSTGRES", "").strip().lower() in ("1", "true", "yes"):
    PG_TEST_URL = _dotenv("TEST_DATABASE_URL")
    if not PG_TEST_URL:
        raise RuntimeError("USE_POSTGRES=1 needs TEST_DATABASE_URL (a separate test database, never production).")
    main_url = _dotenv("DATABASE_URL")
    if main_url and _host(PG_TEST_URL) == _host(main_url):  # a Neon branch has its own endpoint host
        raise RuntimeError("TEST_DATABASE_URL points at the DATABASE_URL host; use a separate Neon branch.")

def pytest_report_header(config):
    """First lines of every run: which database the suite is testing (never the URL itself)."""
    return f"twiggy test database: {'postgresql (TEST_DATABASE_URL, Neon test branch)' if PG_TEST_URL else 'sqlite'}"


ENV_KEYS = [
    "DATABASE_URL", "TEST_DATABASE_URL", "JWT_OR_TOKEN_PEPPER", "ANTHROPIC_API_KEY", "CLAUDE_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "LLM_MODEL_PRIMARY",
    "LLM_MODEL_FALLBACK", "PEXELS_API_KEY", "UNSPLASH_ACCESS_KEY", "OPEN_METEO_BASE_URL",
    "NOMINATIM_USER_AGENT", "FRONTEND_ORIGIN", "BACKEND_PUBLIC_URL", "SARVAM_API_KEY",
    "BREVO_API_KEY", "BREVO_SENDER_EMAIL", "RESEND_API_KEY", "VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY", "VAPID_SUBJECT",
    "USDA_FDC_API_KEY", "ANAKIN_API_KEY", "PIXABAY_API_KEY", "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET",
    "RAZORPAY_WEBHOOK_SECRET", "SENTRY_DSN", "EMAIL_REAL_ALLOWLIST",
]
# OPENROUTER_API_KEY may exist in the developer's system environment (it does on the owner's
# machine); blanking every key here is what makes "works with all keys empty" a tested claim.
for _k in ENV_KEYS:
    os.environ[_k] = ""
os.environ["WEATHER_LIVE"] = "false"
os.environ["USE_POSTGRES"] = "false"  # read above; Settings built elsewhere in the suite stay on SQLite
# Genie rate limits are off for the suite (one test client IP runs hundreds of turns); test_llm_provider.py
# turns them on with explicit settings and checks the 429.
os.environ["GENIE_RATE_PER_USER_PER_MIN"] = "0"
os.environ["GENIE_RATE_PER_IP_PER_MIN"] = "0"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Dish, Restaurant, User  # noqa: E402
from app.services.context import Ctx  # noqa: E402


def _reset_postgres(url: str) -> None:
    """Empty the TEST database only (guarded above), so migrations and seed run from scratch."""
    from sqlalchemy import text

    from app.db import make_engine

    engine = make_engine(url)
    with engine.begin() as c:
        c.execute(text("drop schema if exists public cascade"))
        c.execute(text("create schema public"))
    engine.dispose()


@pytest.fixture(scope="session")
def settings(tmp_path_factory) -> Settings:
    if PG_TEST_URL:
        s = Settings(_env_file=None, database_url=PG_TEST_URL, use_postgres=True)
        _reset_postgres(s.sqlalchemy_url)
        return s
    db_file = tmp_path_factory.mktemp("db") / "test.db"
    return Settings(_env_file=None, database_url=f"sqlite:///{db_file.as_posix()}")


@pytest.fixture(scope="session")
def app(settings):
    return create_app(settings)


@pytest.fixture(scope="session")
def client(app):
    with TestClient(app) as c:  # runs lifespan: migrate + seed
        yield c


@pytest.fixture
def db(app, client):
    session = app.state.SessionLocal()
    yield session
    session.close()


@pytest.fixture
def new_user(client):
    """Create a fresh user through the real eval-token contract; returns (token, headers)."""

    def make(diet="nonveg", allergens=(), city="Bengaluru", budget=500):
        r = client.post("/api/eval/token", json={"diet": diet, "allergens": list(allergens), "city": city,
                                                 "budget": budget})
        assert r.status_code == 200, r.text
        token = r.json()["token"]
        return token, {"Authorization": f"Bearer {token}"}

    return make


@pytest.fixture
def web_user(client, monkeypatch):
    """A real web account, made the way the app makes one: sign up with the onboarding answers, then the email
    code from the dev mailbox. Returns (email, headers). There is no guest mode to shortcut this.
    The shared test client is one IP that signs up many accounts, so the per-IP email limit is lifted here
    (test_email_auth.py checks that limit on its own)."""
    import itertools
    import re

    from app.services import email_auth

    monkeypatch.setattr(email_auth, "SENDS_PER_IP", 10_000)

    counter = itertools.count()

    def make(diet="veg", allergens=(), city="Bengaluru", name="Test Person", budget=500):
        email = f"web.{uuid.uuid4().hex[:10]}.{next(counter)}@example.com"
        r = client.post("/api/auth/signup", json={"email": email, "password": "correct horse 9", "name": name,
                                                  "diet": diet, "allergens": list(allergens), "city": city,
                                                  "default_budget": budget})
        assert r.status_code == 201, r.text
        h = {"Authorization": f"Bearer {r.json()['token']}"}
        body = client.get("/api/dev/mailbox", params={"email": email}).json()[0]["body"]
        code = re.search(r"\b(\d{6})\b", body).group(1)
        assert client.post("/api/auth/email/verify", headers=h, json={"code": code}).status_code == 200
        return email, h

    return make


@pytest.fixture
def ctx_for(client, db, settings, new_user):
    """A service-layer Ctx for a fresh user, to test services without HTTP."""

    def make(actor="web", **profile):
        _, headers = new_user(**profile)
        user_id = client.get("/api/me", headers=headers).json()["id"]
        return Ctx(db=db, user=db.get(User, user_id), settings=settings, actor=actor)

    return make


def find_dish(db, base_name: str, *, is_open: bool = True, city: str | None = None,
              not_restaurant: str | None = None) -> Dish:
    """First matching dish whose restaurant delivers to its city centre (eval users live there)."""
    from app.services.geo import CITY_CENTRES, haversine_km

    q = (select(Dish).join(Restaurant, Dish.restaurant_id == Restaurant.id)
         .where(Dish.base_name == base_name, Restaurant.is_open.is_(is_open)))
    if city:
        q = q.where(Restaurant.city == city)
    if not_restaurant:
        q = q.where(Restaurant.id != not_restaurant)
    for dish in db.scalars(q.order_by(Dish.id)):
        r = dish.restaurant
        if haversine_km(*CITY_CENTRES[r.city], r.lat, r.lng) <= 12.5:
            return dish
    raise AssertionError(f"no deliverable {base_name} (open={is_open}, city={city})")

"""Migrate and seed the Postgres database in DATABASE_URL (Neon), or check it. Never prints the URL or password.

Usage (from the repo root):
  backend/.venv/Scripts/python scripts/neon_db.py upgrade      # alembic upgrade head + idempotent seed
  backend/.venv/Scripts/python scripts/neon_db.py check        # revision, row counts, server version
  backend/.venv/Scripts/python scripts/neon_db.py check --url-env TEST_DATABASE_URL

The URL is read from the environment or the repo-root .env (variable named by --url-env, default DATABASE_URL).
Every line of output passes through config.redact().
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def read_url(name: str) -> str:
    if os.environ.get(name, "").strip():
        return os.environ[name].strip()
    env = ROOT / ".env"
    if env.exists():
        for raw in env.read_text(encoding="utf-8").splitlines():
            k, sep, v = raw.strip().partition("=")
            if sep and k.strip() == name:
                return v.strip().strip('"').strip("'")
    return ""


def main() -> int:
    from sqlalchemy import text

    from app.config import Settings, redact
    from app.db import make_engine

    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["upgrade", "check"])
    ap.add_argument("--url-env", default="DATABASE_URL")
    args = ap.parse_args()
    url = read_url(args.url_env)
    if not url or url.startswith("sqlite"):
        print(f"{args.url_env} is not a Postgres URL; nothing to do.")
        return 2
    settings = Settings(_env_file=None, database_url=url, use_postgres=True)
    engine = make_engine(settings.sqlalchemy_url)
    try:
        if args.action == "upgrade":
            from app.migrate import upgrade_to_head
            from app.seed import seed_if_empty

            upgrade_to_head(engine)
            summary = seed_if_empty(engine)
            print("seeded:", f"{summary.restaurants} restaurants, {summary.dishes} dishes" if summary
                  else "already seeded (no change)")
        with engine.connect() as c:
            print("server:", c.execute(text("show server_version")).scalar())
            pg = c.connection.dbapi_connection.pgconn  # our client connection (to Neon's pooler)
            print("client TLS:", bool(pg.ssl_in_use))
            print("alembic revision:", c.execute(text("select version_num from alembic_version")).scalar())
            for table in ("restaurants", "dishes", "users", "orders", "genie_turn_usage"):
                print(f"{table}:", c.execute(text(f"select count(*) from {table}")).scalar())
            ids = c.execute(text("select min(id), max(id) from restaurants")).one()
            print("restaurant ids:", ids[0], "to", ids[1])
    except Exception as err:  # print the kind of failure, never the connection string
        print("FAILED:", type(err).__name__, redact(str(err))[:400])
        return 1
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

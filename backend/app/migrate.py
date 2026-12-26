"""Run Alembic migrations programmatically (used by the seed script and app startup)."""

from __future__ import annotations

from collections.abc import Callable

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine

from .config import BACKEND_DIR


def alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return cfg


def _run(engine: Engine, step: Callable[[Config], None]) -> None:
    cfg = alembic_config()
    with engine.connect() as conn:
        sqlite = conn.dialect.name == "sqlite"
        if sqlite:
            # SQLite cannot ALTER most of a table, so Alembic's batch mode rebuilds it (copy, drop, rename).
            # With foreign keys enforced, dropping a table that orders still reference fails. SQLite's own
            # procedure: switch enforcement off OUTSIDE the transaction, migrate, then verify with
            # foreign_key_check. Postgres alters tables in place and needs none of this.
            conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
            conn.commit()
        with conn.begin():
            # Hand Alembic our live connection, so the URL (and any password in it) never goes
            # through alembic.ini or a log line.
            cfg.attributes["connection"] = conn
            step(cfg)
        if sqlite:
            broken = conn.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            conn.commit()
            if broken:
                raise RuntimeError(f"migration left {len(broken)} broken foreign key references")


def upgrade_to_head(engine: Engine) -> None:
    _run(engine, lambda cfg: command.upgrade(cfg, "head"))


def downgrade_to(engine: Engine, revision: str) -> None:
    _run(engine, lambda cfg: command.downgrade(cfg, revision))


def revision_status(engine: Engine) -> tuple[str | None, str | None]:
    """(revision the database is at, newest revision in the code), read from alembic_version and the migration
    scripts. The start-up log prints both, so a deploy shows the migration it reached without a shell."""
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory

    with engine.connect() as conn:
        current = MigrationContext.configure(conn).get_current_revision()
    return current, ScriptDirectory.from_config(alembic_config()).get_current_head()

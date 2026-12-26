"""Alembic environment.

Two ways in:
- programmatic (app startup, seed script, tests): app.migrate passes a live connection
  in config.attributes["connection"];
- CLI (`alembic upgrade head`, `alembic revision --autogenerate`): the URL comes from the
  app Settings, i.e. DATABASE_URL or the SQLite fallback. It is never written to a file.
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app import models  # noqa: F401  (registers every table on Base.metadata)
from app.config import get_settings
from app.db import Base

config = context.config
target_metadata = Base.metadata


def run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=connection.dialect.name == "sqlite",  # SQLite needs batch mode for ALTER
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


connection = config.attributes.get("connection")
if connection is not None:
    run(connection)
else:
    if config.config_file_name is not None:
        fileConfig(config.config_file_name, disable_existing_loggers=False)
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = get_settings().sqlalchemy_url
    engine = engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with engine.connect() as conn:
        run(conn)

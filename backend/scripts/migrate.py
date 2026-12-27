"""Applies pending Alembic migrations, baselining a database that predates migrations.

Three cases:
  1. `alembic_version` already exists -> this database has been migrated before; just
     `upgrade head`.
  2. No `alembic_version`, but every table `0001_baseline` describes already exists -> a database
     that already has the baseline schema. Stamp it at `0001_baseline` (never running 0001's own
     statements against it), then `upgrade head` to apply everything since.
  3. Fewer tables than the baseline describes -> a genuinely empty (or partial) database.
     `upgrade head` runs `0001_baseline` from scratch like any other migration; a partial schema
     fails loudly instead of serving against a guessed version.

Run via `uv run poe migrate` locally, or from `deploy/entrypoint.sh` in the container — never from
the app itself; a failed migration aborts the container instead of serving traffic against a stale
schema.
"""

from __future__ import annotations

import asyncio
import pathlib

import alembic.command
import alembic.config
import sqlalchemy as sa
from sqlalchemy.ext import asyncio as sa_asyncio

from olheidor.application import settings as application_settings
from olheidor.persistence.configuration import database as persistence_database

_BACKEND_DIR = pathlib.Path(__file__).resolve().parent.parent
_BASELINE = "0001_baseline"
# The tables 0001_baseline creates — deliberately frozen here rather than read from the current
# Base.metadata, so a later migration adding a table never invalidates this baseline check.
_BASELINE_TABLES = (
    "source",
    "attribute",
    "coverage",
    "entity",
    "entity_value",
    "observation",
    "observation_value",
    "watch",
    "watch_revision",
    "criterion",
    "trigger",
    "subscription",
    "scan",
)


async def _existing_tables(url: str, names: tuple[str, ...]) -> set[str]:
    engine = sa_asyncio.create_async_engine(url, connect_args=persistence_database.mysql_connect_args())
    try:
        async with engine.connect() as conn:
            query = sa.text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = DATABASE() AND table_name IN :names",
            ).bindparams(sa.bindparam("names", expanding=True))
            result = await conn.execute(query, {"names": names})
            return {row[0] for row in result}
    finally:
        await engine.dispose()


def main() -> None:
    settings = application_settings.Settings()
    tables = asyncio.run(_existing_tables(settings.mysql.url, ("alembic_version", *_BASELINE_TABLES)))

    config = alembic.config.Config(str(_BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))

    if "alembic_version" not in tables and set(_BASELINE_TABLES) <= tables:
        alembic.command.stamp(config, _BASELINE)

    alembic.command.upgrade(config, "head")


if __name__ == "__main__":
    main()

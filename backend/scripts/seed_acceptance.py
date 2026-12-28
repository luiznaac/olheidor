"""Applies the acceptance-only catalog fixture (sources and attributes) idempotently.

Run via `uv run poe seed:acceptance` from the acceptance runbook after migrations and before the
app serves. It is not part of the production container entrypoint and never touches watches.
"""

from __future__ import annotations

import asyncio
import pathlib

import sqlalchemy as sa
from sqlalchemy.ext import asyncio as sa_asyncio

from olheidor.application import settings as application_settings
from olheidor.persistence.configuration import database as persistence_database

_ROOT = pathlib.Path(__file__).resolve().parents[2]
_FIXTURE = _ROOT / "docs" / "acceptance" / "fixtures" / "seed.sql"


def _statements(sql: str) -> list[str]:
    lines = [line for line in sql.splitlines() if not line.lstrip().startswith("--")]
    return [chunk.strip() for chunk in "\n".join(lines).split(";") if chunk.strip()]


async def _apply(url: str, statements: list[str]) -> None:
    engine = sa_asyncio.create_async_engine(url, connect_args=persistence_database.mysql_connect_args())
    try:
        async with engine.begin() as conn:
            for statement in statements:
                await conn.execute(sa.text(statement))
    finally:
        await engine.dispose()


def main() -> None:
    settings = application_settings.Settings()
    statements = _statements(_FIXTURE.read_text(encoding="utf-8"))
    asyncio.run(_apply(settings.mysql.url, statements))


if __name__ == "__main__":
    main()

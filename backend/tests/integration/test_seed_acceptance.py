"""The acceptance catalog fixture applies cleanly and is idempotent."""

from __future__ import annotations

import asyncio
import os
import pathlib
import subprocess
import sys

import sqlalchemy as sa

from olheidor.application.container import Container
from olheidor.application.settings import Settings

_BACKEND_DIR = pathlib.Path(__file__).resolve().parents[2]
_SEED_SCRIPT = _BACKEND_DIR / "scripts" / "seed_acceptance.py"
_STORE_TABLES = (
    "coverage",
    "entity_value",
    "observation_value",
    "observation",
    "entity",
    "scan",
    "subscription",
    "trigger",
    "criterion",
    "watch_revision",
    "watch",
    "attribute",
    "source",
)


async def test_seed_acceptance_applies_the_catalog_fixture_idempotently(
    container: Container,
    settings: Settings,
    watch_database: object,
) -> None:
    async with container.engine.begin() as conn:
        await conn.execute(sa.text("SET FOREIGN_KEY_CHECKS = 0"))
        for table in _STORE_TABLES:
            await conn.execute(sa.text(f"TRUNCATE TABLE `{table}`"))
        await conn.execute(sa.text("SET FOREIGN_KEY_CHECKS = 1"))

    env = {
        **os.environ,
        "MYSQL__HOST": settings.mysql.host,
        "MYSQL__PORT": str(settings.mysql.port),
        "MYSQL__USER": settings.mysql.user,
        "MYSQL__PASSWORD": settings.mysql.password,
        "MYSQL__DATABASE": settings.mysql.database,
    }
    for _ in range(2):
        result = await asyncio.to_thread(
            subprocess.run,
            [sys.executable, str(_SEED_SCRIPT)],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    async with container.engine.connect() as conn:
        sources = (await conn.execute(sa.text("SELECT slug FROM source ORDER BY slug"))).scalars().all()
        attributes = (await conn.execute(sa.text("SELECT code FROM attribute ORDER BY code"))).scalars().all()

    assert list(sources) == ["chavesnamao", "festval", "muffato", "sydra", "una"]
    assert list(attributes) == ["area", "category", "list_price", "neighbourhood", "price", "rooms", "unit"]

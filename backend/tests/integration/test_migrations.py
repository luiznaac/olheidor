"""The guard that keeps `alembic/versions/` and the SQLAlchemy entities from drifting apart, plus
the observation store's rows-only and boot-migration contracts (ADR 0001, ADR 0002).

A plain (non-async) test: `alembic.command.upgrade` runs its own `asyncio.run()` internally (see
`alembic/env.py`), which cannot happen from inside a running event loop.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import pathlib
import subprocess
import sys
from collections.abc import Iterator

import alembic.autogenerate
import alembic.command
import alembic.config
import alembic.runtime.migration
import pytest
import sqlalchemy as sa
from sqlalchemy.ext import asyncio as sa_asyncio
from testcontainers import mysql as testcontainers_mysql

# Populates Base.metadata as a side effect of import, same as alembic/env.py.
from olheidor.persistence.briefing import entity as _briefing_entity  # noqa: F401
from olheidor.persistence.configuration import base as persistence_base
from olheidor.persistence.configuration import database as persistence_database
from olheidor.persistence.observation import entity as _entity  # noqa: F401
from tests.fixtures import OBSERVATION_STORE_TABLES

_BACKEND_DIR = pathlib.Path(__file__).resolve().parent.parent.parent
_HEAD = "0002_briefing_error"


def _database_url(mysql: testcontainers_mysql.MySqlContainer) -> str:
    return (
        f"mysql+asyncmy://{mysql.username}:{mysql.password}"
        f"@{mysql.get_container_host_ip()}:{mysql.get_exposed_port(3306)}/{mysql.dbname}"
    )


def _engine(url: str) -> sa_asyncio.AsyncEngine:
    return sa_asyncio.create_async_engine(url, connect_args=persistence_database.mysql_connect_args())


async def _reset_database(url: str) -> None:
    engine = _engine(url)
    try:
        async with engine.begin() as conn:
            result = await conn.execute(sa.text("SHOW TABLES"))
            tables = [row[0] for row in result]
            await conn.execute(sa.text("SET FOREIGN_KEY_CHECKS = 0"))
            for table in tables:
                await conn.execute(sa.text(f"DROP TABLE IF EXISTS `{table}`"))
            await conn.execute(sa.text("SET FOREIGN_KEY_CHECKS = 1"))
    finally:
        await engine.dispose()


@contextlib.contextmanager
def _env_for(mysql: testcontainers_mysql.MySqlContainer) -> Iterator[str]:
    env = {
        "MYSQL__HOST": mysql.get_container_host_ip(),
        "MYSQL__PORT": str(mysql.get_exposed_port(3306)),
        "MYSQL__USER": mysql.username,
        "MYSQL__PASSWORD": mysql.password,
        "MYSQL__DATABASE": mysql.dbname,
    }
    previous = {key: os.environ.get(key) for key in env}
    os.environ.update(env)
    url = _database_url(mysql)
    asyncio.run(_reset_database(url))
    try:
        yield url
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _alembic_config() -> alembic.config.Config:
    config = alembic.config.Config(str(_BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    return config


async def _tables(url: str) -> set[str]:
    engine = _engine(url)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(sa.text("SHOW TABLES"))
            return {row[0] for row in result}
    finally:
        await engine.dispose()


async def _pending_diff(url: str) -> list[object]:
    engine = _engine(url)
    try:
        async with engine.connect() as conn:

            def _compare(sync_conn: object) -> list[object]:
                context = alembic.runtime.migration.MigrationContext.configure(sync_conn)
                return list(alembic.autogenerate.compare_metadata(context, persistence_base.Base.metadata))

            return await conn.run_sync(_compare)
    finally:
        await engine.dispose()


async def _alembic_version(url: str) -> str | None:
    engine = _engine(url)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(sa.text("SELECT version_num FROM alembic_version"))
            row = result.first()
            return None if row is None else str(row[0])
    finally:
        await engine.dispose()


async def _insert_new_concern_rows(url: str) -> None:
    statements = [
        "INSERT INTO source (slug, name, platform, created_at) VALUES ('bike-shop', 'Bike Shop', 'custom', NOW(6))",
        (
            "INSERT INTO attribute (code, label, value_type, unit) VALUES "
            "('price', 'Price', 'money', 'BRL'), "
            "('wheel_size', 'Wheel size', 'area', 'in'), "
            "('gears', 'Gears', 'integer', NULL), "
            "('frame_material', 'Frame material', 'enum', NULL)"
        ),
        (
            "INSERT INTO coverage (source_id, attribute_id) "
            "SELECT s.id, a.id FROM source s CROSS JOIN attribute a WHERE s.slug = 'bike-shop'"
        ),
        "INSERT INTO watch (paused, created_at, updated_at) VALUES (0, NOW(6), NOW(6))",
        (
            "INSERT INTO watch_revision (watch_id, revision, name, concern, created_at) "
            "SELECT w.id, 1, 'Light road bikes', 'cycling', NOW(6) FROM watch w"
        ),
        (
            "INSERT INTO criterion (watch_revision_id, attribute_id, operator, money_value) "
            "SELECT wr.id, a.id, 'lte', 5000.00 FROM watch_revision wr CROSS JOIN attribute a "
            "WHERE a.code = 'price'"
        ),
        (
            "INSERT INTO `trigger` (watch_revision_id, attribute_id, trigger_type, percent_threshold) "
            "SELECT wr.id, a.id, 'drop', 10.00 FROM watch_revision wr CROSS JOIN attribute a "
            "WHERE a.code = 'price'"
        ),
        (
            "INSERT INTO subscription (watch_id, source_id, next_scan_at, created_at) "
            "SELECT w.id, s.id, NOW(6), NOW(6) FROM watch w CROSS JOIN source s WHERE s.slug = 'bike-shop'"
        ),
        (
            "INSERT INTO scan (subscription_id, started_at, status, coverage, hit_count) "
            "SELECT sub.id, NOW(6), 'SUCCESS', 'COMPLETE', 1 FROM subscription sub"
        ),
        (
            "INSERT INTO entity (source_id, source_entity_id, url, title, first_seen_at, last_seen_at) "
            "SELECT s.id, 'bike-42', 'https://bike.example/42', 'Steel road bike', NOW(6), NOW(6) "
            "FROM source s WHERE s.slug = 'bike-shop'"
        ),
        (
            "INSERT INTO observation (scan_id, entity_id, observed_at, is_suspect) "
            "SELECT sc.id, e.id, NOW(6), 0 FROM scan sc CROSS JOIN entity e"
        ),
        (
            "INSERT INTO observation_value (observation_id, attribute_id, money_value) "
            "SELECT o.id, a.id, 4200.00 FROM observation o CROSS JOIN attribute a WHERE a.code = 'price'"
        ),
        (
            "INSERT INTO entity_value (entity_id, attribute_id, observation_id, money_value, updated_at) "
            "SELECT e.id, a.id, o.id, 4200.00, NOW(6) FROM entity e CROSS JOIN attribute a CROSS JOIN observation o "
            "WHERE a.code = 'price'"
        ),
        "UPDATE subscription SET baseline_observation_id = (SELECT id FROM observation LIMIT 1)",
    ]
    engine = _engine(url)
    try:
        async with engine.begin() as conn:
            for statement in statements:
                await conn.execute(sa.text(statement))
    finally:
        await engine.dispose()


async def _assert_rejected(url: str, statements: list[str]) -> None:
    for statement in statements:
        engine = _engine(url)
        try:
            with pytest.raises(sa.exc.DatabaseError):
                async with engine.begin() as conn:
                    await conn.execute(sa.text(statement))
        finally:
            await engine.dispose()


async def _drop_alembic_version(url: str) -> None:
    engine = _engine(url)
    try:
        async with engine.begin() as conn:
            await conn.execute(sa.text("DROP TABLE alembic_version"))
    finally:
        await engine.dispose()


def _run_migrate_script() -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(_BACKEND_DIR / "scripts" / "migrate.py")],
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.integration
def test_migrations_produce_exactly_the_schema_the_entities_declare(
    mysql: testcontainers_mysql.MySqlContainer,
) -> None:
    with _env_for(mysql) as url:
        # A logger created before the migration must survive it: Alembic's
        # `fileConfig` defaults to disabling every existing logger.
        sentinel = logging.getLogger("olheidor.integration.migration_sentinel")
        try:
            alembic.command.upgrade(_alembic_config(), "head")
            assert sentinel.disabled is False

            assert asyncio.run(_tables(url)) >= OBSERVATION_STORE_TABLES
            assert asyncio.run(_pending_diff(url)) == []
        finally:
            sentinel.disabled = False


@pytest.mark.integration
def test_observation_store_accepts_a_new_concern_with_rows_only(
    mysql: testcontainers_mysql.MySqlContainer,
) -> None:
    with _env_for(mysql) as url:
        alembic.command.upgrade(_alembic_config(), "head")

        asyncio.run(_insert_new_concern_rows(url))

        assert asyncio.run(_tables(url)) >= OBSERVATION_STORE_TABLES


@pytest.mark.integration
def test_observation_store_rejects_malformed_values_and_triggers(
    mysql: testcontainers_mysql.MySqlContainer,
) -> None:
    with _env_for(mysql) as url:
        alembic.command.upgrade(_alembic_config(), "head")
        asyncio.run(_insert_new_concern_rows(url))

        asyncio.run(
            _assert_rejected(
                url,
                [
                    "UPDATE entity_value SET money_value = NULL",
                    (
                        "INSERT INTO `trigger` (watch_revision_id, attribute_id, trigger_type) "
                        "SELECT wr.id, a.id, 'new' FROM watch_revision wr CROSS JOIN attribute a "
                        "WHERE a.code = 'price'"
                    ),
                    (
                        "INSERT INTO `trigger` (watch_revision_id, attribute_id, trigger_type) "
                        "SELECT wr.id, a.id, 'drop' FROM watch_revision wr CROSS JOIN attribute a "
                        "WHERE a.code = 'price'"
                    ),
                ],
            )
        )


@pytest.mark.integration
def test_migrate_script_applies_pending_migrations_at_boot(
    mysql: testcontainers_mysql.MySqlContainer,
) -> None:
    with _env_for(mysql) as url:
        result = _run_migrate_script()

        assert result.returncode == 0, result.stderr
        assert asyncio.run(_alembic_version(url)) == _HEAD
        assert asyncio.run(_tables(url)) >= OBSERVATION_STORE_TABLES


@pytest.mark.integration
def test_migrate_script_baselines_a_pre_migration_schema_instead_of_rerunning(
    mysql: testcontainers_mysql.MySqlContainer,
) -> None:
    with _env_for(mysql) as url:
        alembic.command.upgrade(_alembic_config(), "0001_baseline")
        asyncio.run(_drop_alembic_version(url))

        result = _run_migrate_script()

        assert result.returncode == 0, result.stderr
        assert asyncio.run(_alembic_version(url)) == _HEAD
        assert asyncio.run(_tables(url)) >= OBSERVATION_STORE_TABLES

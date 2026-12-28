"""Integration harness — the `integrationTest` module equivalent.

Spins up a real MySQL via Testcontainers (needs a Docker daemon) and boots the
actual FastAPI app in-process, driven over ASGI by httpx. External HTTP is
faked per-test with `pytest-httpserver`.
"""

from __future__ import annotations

import asyncio
import os
import pathlib
from collections.abc import AsyncIterator, Iterator

import alembic.command
import alembic.config
import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy.ext import asyncio as sa_asyncio
from testcontainers.mysql import MySqlContainer

from olheidor.application.container import Container
from olheidor.application.settings import MySqlConfig, Settings
from olheidor.persistence.configuration import database as persistence_database
from tests.fixtures import OBSERVATION_STORE_TABLES

_BACKEND_DIR = pathlib.Path(__file__).resolve().parents[2]
_CATALOG_SEED = (
    "INSERT INTO source (slug, name, platform, created_at) VALUES "
    "('shop-a', 'Shop A', 'nuvemshop', NOW(6)), "
    "('shop-b', 'Shop B', 'vtex', NOW(6)), "
    "('shop-c', 'Shop C', 'custom', NOW(6))",
    "INSERT INTO attribute (code, label, value_type, unit) VALUES "
    "('price', 'Price', 'money', 'BRL'), "
    "('rooms', 'Rooms', 'integer', NULL), "
    "('neighbourhood', 'Neighbourhood', 'enum', NULL), "
    "('area', 'Private area', 'area', 'm2')",
)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        item.add_marker("integration")


@pytest.fixture(scope="session")
def mysql() -> Iterator[MySqlContainer]:
    with MySqlContainer("mysql:8.4") as container:
        yield container


@pytest.fixture
def settings(mysql: MySqlContainer) -> Settings:
    return Settings(
        app_env="test",
        mysql=MySqlConfig(
            host=mysql.get_container_host_ip(),
            port=int(mysql.get_exposed_port(3306)),
            user=mysql.username,
            password=mysql.password,
            database=mysql.dbname,
        ),
    )


@pytest.fixture
async def container(settings: Settings) -> AsyncIterator[Container]:
    instance = Container(settings)
    try:
        yield instance
    finally:
        await instance.aclose()


@pytest.fixture
async def client(container: Container) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=container.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http_client:
        yield http_client


def _alembic_config() -> alembic.config.Config:
    config = alembic.config.Config(str(_BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    return config


async def _reset_and_seed(settings: Settings) -> None:
    engine = sa_asyncio.create_async_engine(
        settings.mysql.url,
        connect_args=persistence_database.mysql_connect_args(),
    )
    try:
        async with engine.begin() as conn:
            await conn.execute(sa.text("SET FOREIGN_KEY_CHECKS = 0"))
            for table in sorted(OBSERVATION_STORE_TABLES):
                await conn.execute(sa.text(f"TRUNCATE TABLE `{table}`"))
            await conn.execute(sa.text("SET FOREIGN_KEY_CHECKS = 1"))
            for statement in _CATALOG_SEED:
                await conn.execute(sa.text(statement))
    finally:
        await engine.dispose()


@pytest.fixture
async def watch_database(settings: Settings) -> AsyncIterator[Settings]:
    env = {
        "MYSQL__HOST": settings.mysql.host,
        "MYSQL__PORT": str(settings.mysql.port),
        "MYSQL__USER": settings.mysql.user,
        "MYSQL__PASSWORD": settings.mysql.password,
        "MYSQL__DATABASE": settings.mysql.database,
    }
    previous = {key: os.environ.get(key) for key in env}
    os.environ.update(env)
    try:
        await asyncio.to_thread(alembic.command.upgrade, _alembic_config(), "head")
        await _reset_and_seed(settings)
        yield settings
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

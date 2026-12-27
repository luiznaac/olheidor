"""SQLAlchemy async engine wiring — the `DatabaseConfig` equivalent."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def mysql_connect_args() -> dict[str, Any]:
    """Asyncmy connect args shared by the app, migrations and their tests.

    MySQL 8+ authenticates accounts with caching_sha2_password; over a non-TLS
    local connection asyncmy refuses to fetch the server's public key unless this
    is enabled, failing every login with error 2061.
    """
    return {"allow_public_key_retrieval": True}


def build_engine(url: str, *, echo: bool = False) -> AsyncEngine:
    return create_async_engine(url, echo=echo, pool_pre_ping=True, connect_args=mysql_connect_args())


def build_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)

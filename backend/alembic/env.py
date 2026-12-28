"""Alembic environment — wired to the app's own `Settings` and `Base.metadata` rather than
duplicating the DB URL or the table list in `alembic.ini`.
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

import sqlalchemy.engine as sa_engine
from alembic import context
from sqlalchemy.ext import asyncio as sa_asyncio

from olheidor.application import settings as application_settings

# Populates Base.metadata as a side effect of import — there is no aggregate "models" module (see
# persistence/configuration/base.py), so every entity module is imported explicitly here. Add a
# new one whenever a new persistence/<feature>/entity.py is added.
from olheidor.persistence.briefing import entity as _briefing_entity  # noqa: F401
from olheidor.persistence.configuration import base as persistence_base
from olheidor.persistence.configuration import database as persistence_database
from olheidor.persistence.observation import entity as _observation_entity  # noqa: F401

config = context.config

# Interpret the config file for Python logging. Keep the app's already-configured loggers alive:
# the default (disable_existing_loggers=True) disables every logger created before this runs, which
# strands telemetry when a migration runs in-process (tests, `poe migrate`).
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = persistence_base.Base.metadata


def _mysql_url() -> str:
    # Imported lazily so `alembic` commands that don't touch the DB (e.g. `alembic history`)
    # never require MYSQL__* to be set.
    return application_settings.Settings().mysql.url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    context.configure(
        url=_mysql_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: sa_engine.Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Run migrations in 'online' mode over asyncmy, like the app itself."""
    connectable = sa_asyncio.create_async_engine(
        _mysql_url(),
        pool_pre_ping=True,
        connect_args=persistence_database.mysql_connect_args(),
    )

    try:
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())

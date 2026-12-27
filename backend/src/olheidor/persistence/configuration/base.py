"""Declarative base for ORM entities.

Entity modules live under `persistence/<feature>/entity.py` (start with
`persistence/observation/entity.py`); import each one in `alembic/env.py` so
autogenerate sees it, and add its matching Alembic revision.
"""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass

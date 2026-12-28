"""Schema contract for the observation store (ADR 0001, ADR 0002).

These assertions drive the SQLAlchemy entities without a database; the
migration-vs-entity drift guard is `tests/integration/test_migrations.py`.
"""

from __future__ import annotations

# Importing the modules populates `Base.metadata`.
from olheidor.persistence.briefing import entity as _briefing_entity  # noqa: F401
from olheidor.persistence.configuration import base as persistence_base
from olheidor.persistence.observation import entity as _entity  # noqa: F401
from tests.fixtures import OBSERVATION_STORE_TABLES, TYPED_VALUE_COLUMNS


def test_observation_store_declares_every_table() -> None:
    assert set(persistence_base.Base.metadata.tables) >= OBSERVATION_STORE_TABLES


def test_value_carrying_tables_have_typed_value_columns() -> None:
    for table_name in ("entity_value", "observation_value", "criterion"):
        columns = set(persistence_base.Base.metadata.tables[table_name].columns.keys())
        assert columns >= TYPED_VALUE_COLUMNS, table_name


def test_entity_is_not_keyed_by_title_and_has_no_price_column() -> None:
    entity = persistence_base.Base.metadata.tables["entity"]
    assert "price" not in entity.columns
    unique_column_sets = set()
    for constraint in entity.constraints:
        if constraint.__class__.__name__ != "UniqueConstraint":
            continue
        unique_column_sets.add(tuple(column.name for column in constraint.columns))
    assert ("source_id", "source_entity_id") in unique_column_sets
    assert all("title" not in columns for columns in unique_column_sets)

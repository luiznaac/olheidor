"""SQLAlchemy adapter for the observation store outbound port."""

from __future__ import annotations

import datetime
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import mysql
from sqlalchemy.ext import asyncio as sa_asyncio

from olheidor.persistence.configuration import timestamps, transaction
from olheidor.persistence.observation import entity
from olheidor.usecase.commons import exceptions
from olheidor.usecase.observation import model


class SqlAlchemyObservationStore:
    async def ensure_source(self, source: model.SourceDescriptor, observed_at: datetime.datetime) -> int:
        """Return the source's row id, inserting the row when the slug is new.

        Args:
            source: The source descriptor read from the adapter.
            observed_at: The read time stamped on a newly created source row.

        Returns:
            The source row id.
        """
        session = transaction.current_session()
        existing = (
            await session.execute(sa.select(entity.SourceEntity).where(entity.SourceEntity.slug == source.slug))
        ).scalar_one_or_none()
        if existing is not None:
            return existing.id
        inserted = await session.execute(
            mysql.insert(entity.SourceEntity)
            .values(
                slug=source.slug,
                name=source.name,
                platform=source.platform,
                created_at=timestamps.to_db(observed_at),
            )
            .on_duplicate_key_update(id=sa.func.last_insert_id(entity.SourceEntity.id))
        )
        return _last_insert_id(inserted, "source", source.slug)

    async def ensure_attributes(self, attributes: Sequence[model.AttributeDefinition]) -> dict[str, int]:
        """Return attribute row ids keyed by code, inserting missing definitions.

        Args:
            attributes: The attributes the adapter declares.

        Returns:
            Attribute row ids keyed by attribute code.
        """
        session = transaction.current_session()
        attribute_ids: dict[str, int] = {}
        for attribute in attributes:
            existing = (
                await session.execute(
                    sa.select(entity.AttributeEntity).where(entity.AttributeEntity.code == attribute.code)
                )
            ).scalar_one_or_none()
            if existing is not None:
                attribute_ids[attribute.code] = existing.id
                continue
            inserted = await session.execute(
                mysql.insert(entity.AttributeEntity)
                .values(
                    code=attribute.code,
                    label=attribute.label,
                    value_type=attribute.value_type.value,
                    unit=attribute.unit,
                )
                .on_duplicate_key_update(id=sa.func.last_insert_id(entity.AttributeEntity.id))
            )
            attribute_ids[attribute.code] = _last_insert_id(inserted, "attribute", attribute.code)
        return attribute_ids

    async def replace_coverage(self, source_id: int, attribute_ids: Sequence[int]) -> None:
        """Replace one source's coverage rows with the declared attribute ids.

        Args:
            source_id: The source row id.
            attribute_ids: The attribute ids the source supplies.
        """
        session = transaction.current_session()
        desired = list(dict.fromkeys(attribute_ids))
        existing = set(
            (
                await session.execute(
                    sa.select(entity.CoverageEntity.attribute_id).where(entity.CoverageEntity.source_id == source_id)
                )
            )
            .scalars()
            .all()
        )
        removed = existing - set(desired)
        if removed:
            await session.execute(
                sa.delete(entity.CoverageEntity).where(
                    entity.CoverageEntity.source_id == source_id,
                    entity.CoverageEntity.attribute_id.in_(removed),
                )
            )
        missing = [attribute_id for attribute_id in desired if attribute_id not in existing]
        if missing:
            await session.execute(
                mysql.insert(entity.CoverageEntity)
                .values([{"source_id": source_id, "attribute_id": attribute_id} for attribute_id in missing])
                .on_duplicate_key_update(attribute_id=entity.CoverageEntity.attribute_id)
            )

    async def record_observation(self, record: model.ObservationRecord) -> None:
        """Upsert the entity and store one observation with its values and current values.

        Args:
            record: The entity observation, target scan/source, attribute id map and read time.

        Raises:
            KeyError: If the record carries an attribute code missing from the id map.
        """
        session = transaction.current_session()
        at = timestamps.to_db(record.observed_at)
        entity_id = await _ensure_entity(session, record, at)

        observation = entity.ObservationEntity(
            scan_id=record.scan_id,
            entity_id=entity_id,
            observed_at=at,
            is_suspect=False,
        )
        session.add(observation)
        await session.flush()

        for attribute_value in record.entity.values:
            attribute_id = record.attribute_ids[attribute_value.attribute_code]
            observation_value = entity.ObservationValueEntity(
                observation_id=observation.id,
                attribute_id=attribute_id,
            )
            _assign_typed(observation_value, attribute_value.value)
            session.add(observation_value)
            await _upsert_entity_value(
                session,
                entity_id=entity_id,
                observation_id=observation.id,
                attribute_id=attribute_id,
                value=attribute_value.value,
                at=at,
            )


async def _ensure_entity(
    session: sa_asyncio.AsyncSession,
    record: model.ObservationRecord,
    at: datetime.datetime,
) -> int:
    entity_row = (
        await session.execute(
            sa.select(entity.EntityEntity).where(
                entity.EntityEntity.source_id == record.source_id,
                entity.EntityEntity.source_entity_id == record.entity.source_entity_id,
            )
        )
    ).scalar_one_or_none()
    if entity_row is not None:
        entity_row.url = record.entity.url
        entity_row.title = record.entity.title
        entity_row.last_seen_at = at
        return entity_row.id
    inserted = await session.execute(
        mysql.insert(entity.EntityEntity)
        .values(
            source_id=record.source_id,
            source_entity_id=record.entity.source_entity_id,
            url=record.entity.url,
            title=record.entity.title,
            first_seen_at=at,
            last_seen_at=at,
        )
        .on_duplicate_key_update(
            id=sa.func.last_insert_id(entity.EntityEntity.id),
            url=record.entity.url,
            title=record.entity.title,
            last_seen_at=at,
        )
    )
    return _last_insert_id(inserted, "entity", record.entity.source_entity_id)


async def _upsert_entity_value(
    session: sa_asyncio.AsyncSession,
    *,
    entity_id: int,
    observation_id: int,
    attribute_id: int,
    value: model.TypedValue,
    at: datetime.datetime,
) -> None:
    await session.execute(
        mysql.insert(entity.EntityValueEntity)
        .values(
            entity_id=entity_id,
            attribute_id=attribute_id,
            observation_id=observation_id,
            updated_at=at,
            money_value=value.money,
            area_value=value.area,
            integer_value=value.integer,
            text_value=value.text,
            enum_value=value.enum,
        )
        .on_duplicate_key_update(
            observation_id=observation_id,
            updated_at=at,
            money_value=value.money,
            area_value=value.area,
            integer_value=value.integer,
            text_value=value.text,
            enum_value=value.enum,
        )
    )


def _last_insert_id(result: sa.Result[Any], table: str, key: str) -> int:
    if not isinstance(result, sa.CursorResult):
        raise exceptions.DataIntegrityError(f"could not resolve the {table} row id for {key}")
    row_id = result.lastrowid
    if row_id is None:
        raise exceptions.DataIntegrityError(f"could not resolve the {table} row id for {key}")
    return int(row_id)


def _assign_typed(
    row: entity.ObservationValueEntity | entity.EntityValueEntity,
    value: model.TypedValue,
) -> None:
    row.money_value = value.money
    row.area_value = value.area
    row.integer_value = value.integer
    row.text_value = value.text
    row.enum_value = value.enum

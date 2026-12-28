"""SQLAlchemy adapter for the observation store outbound port."""

from __future__ import annotations

import datetime
from collections.abc import Sequence

import sqlalchemy as sa

from olheidor.persistence.configuration import transaction
from olheidor.persistence.observation import entity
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
        row = entity.SourceEntity(
            slug=source.slug,
            name=source.name,
            platform=source.platform,
            created_at=_db_time(observed_at),
        )
        session.add(row)
        await session.flush()
        return row.id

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
            row = entity.AttributeEntity(
                code=attribute.code,
                label=attribute.label,
                value_type=attribute.value_type.value,
                unit=attribute.unit,
            )
            session.add(row)
            await session.flush()
            attribute_ids[attribute.code] = row.id
        return attribute_ids

    async def replace_coverage(self, source_id: int, attribute_ids: Sequence[int]) -> None:
        """Replace one source's coverage rows with the declared attribute ids.

        Args:
            source_id: The source row id.
            attribute_ids: The attribute ids the source supplies.
        """
        session = transaction.current_session()
        await session.execute(sa.delete(entity.CoverageEntity).where(entity.CoverageEntity.source_id == source_id))
        session.add_all(
            [
                entity.CoverageEntity(source_id=source_id, attribute_id=attribute_id)
                for attribute_id in dict.fromkeys(attribute_ids)
            ]
        )

    async def record_observation(self, record: model.ObservationRecord) -> None:
        """Upsert the entity and store one observation with its values and current values.

        Args:
            record: The entity observation, target scan/source, attribute id map and read time.

        Raises:
            KeyError: If the record carries an attribute code missing from the id map.
        """
        session = transaction.current_session()
        at = _db_time(record.observed_at)
        entity_row = (
            await session.execute(
                sa.select(entity.EntityEntity).where(
                    entity.EntityEntity.source_id == record.source_id,
                    entity.EntityEntity.source_entity_id == record.entity.source_entity_id,
                )
            )
        ).scalar_one_or_none()
        if entity_row is None:
            entity_row = entity.EntityEntity(
                source_id=record.source_id,
                source_entity_id=record.entity.source_entity_id,
                url=record.entity.url,
                title=record.entity.title,
                first_seen_at=at,
                last_seen_at=at,
            )
            session.add(entity_row)
            await session.flush()
        else:
            entity_row.url = record.entity.url
            entity_row.title = record.entity.title
            entity_row.last_seen_at = at

        observation = entity.ObservationEntity(
            scan_id=record.scan_id,
            entity_id=entity_row.id,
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

            entity_value = (
                await session.execute(
                    sa.select(entity.EntityValueEntity).where(
                        entity.EntityValueEntity.entity_id == entity_row.id,
                        entity.EntityValueEntity.attribute_id == attribute_id,
                    )
                )
            ).scalar_one_or_none()
            if entity_value is None:
                entity_value = entity.EntityValueEntity(
                    entity_id=entity_row.id,
                    attribute_id=attribute_id,
                    observation_id=observation.id,
                    updated_at=at,
                )
                session.add(entity_value)
            else:
                entity_value.observation_id = observation.id
                entity_value.updated_at = at
            _assign_typed(entity_value, attribute_value.value)


def _assign_typed(
    row: entity.ObservationValueEntity | entity.EntityValueEntity,
    value: model.TypedValue,
) -> None:
    row.money_value = value.money
    row.area_value = value.area
    row.integer_value = value.integer
    row.text_value = value.text
    row.enum_value = value.enum


def _db_time(value: datetime.datetime) -> datetime.datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(datetime.UTC).replace(tzinfo=None)

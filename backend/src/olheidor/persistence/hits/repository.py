"""SQLAlchemy adapter for the hit evaluation outbound port."""

from __future__ import annotations

import collections
import datetime
from collections.abc import Sequence

import sqlalchemy as sa
import sqlalchemy.ext.asyncio as sa_asyncio

from olheidor.persistence.configuration import transaction
from olheidor.persistence.observation import entity as orm
from olheidor.persistence.watch import repository as watch_repository
from olheidor.usecase.commons import exceptions
from olheidor.usecase.hits import model
from olheidor.usecase.observation import model as observation_model


class SqlAlchemyHitRepository:
    async def load_scan_subject(self, scan_id: int) -> model.ScanSubject:
        """Load the scan's watch revision, source coverage and entity observation history.

        Args:
            scan_id: The scan whose observations are evaluated.

        Returns:
            The complete subject the pure hit evaluator reads.

        Raises:
            ResourceNotFoundError: If the scan, subscription, watch or source row is missing.
        """
        session = transaction.current_session()
        scan = await session.get(orm.ScanEntity, scan_id)
        if scan is None:
            raise exceptions.ResourceNotFoundError("scan", str(scan_id))
        subscription = await session.get(orm.SubscriptionEntity, scan.subscription_id)
        if subscription is None:
            raise exceptions.ResourceNotFoundError("subscription", str(scan.subscription_id))
        source = await session.get(orm.SourceEntity, subscription.source_id)
        if source is None:
            raise exceptions.ResourceNotFoundError("source", str(subscription.source_id))
        watch = await watch_repository.WatchRepository().get_watch(subscription.watch_id)
        covered = frozenset(
            (
                await session.execute(
                    sa.select(orm.AttributeEntity.code)
                    .join(orm.CoverageEntity, orm.CoverageEntity.attribute_id == orm.AttributeEntity.id)
                    .where(orm.CoverageEntity.source_id == subscription.source_id)
                )
            )
            .scalars()
            .all()
        )
        current_rows = (
            await session.execute(
                sa.select(orm.ObservationEntity, orm.EntityEntity)
                .join(orm.EntityEntity, orm.ObservationEntity.entity_id == orm.EntityEntity.id)
                .where(orm.ObservationEntity.scan_id == scan_id)
                .order_by(orm.ObservationEntity.entity_id)
            )
        ).all()
        entity_ids = [entity.id for _, entity in current_rows]
        previous_by_entity = await _latest_previous(
            session,
            entity_ids,
            subscription_id=subscription.id,
            scan_id=scan_id,
            non_suspect_only=False,
        )
        baseline_by_entity = await _latest_previous(
            session,
            entity_ids,
            subscription_id=subscription.id,
            scan_id=scan_id,
            non_suspect_only=True,
        )
        observation_ids = {observation.id for observation, _ in current_rows}
        observation_ids.update(row.id for row in previous_by_entity.values())
        observation_ids.update(row.id for row in baseline_by_entity.values())
        values_by_observation = await _values_by_observation(session, sorted(observation_ids))
        entities = []
        for observation, entity in current_rows:
            previous_row = previous_by_entity.get(entity.id)
            baseline_row = baseline_by_entity.get(entity.id)
            entities.append(
                model.EntityHistory(
                    entity_id=entity.id,
                    source_entity_id=entity.source_entity_id,
                    url=entity.url,
                    title=entity.title,
                    current=_snapshot(observation, values_by_observation.get(observation.id, {})),
                    previous=_snapshot_or_none(previous_row, values_by_observation),
                    baseline=_snapshot_or_none(baseline_row, values_by_observation),
                )
            )
        return model.ScanSubject(
            scan_id=scan.id,
            subscription_id=subscription.id,
            watch_id=subscription.watch_id,
            source_slug=source.slug,
            criteria=watch.revision.criteria,
            triggers=watch.revision.triggers,
            covered_attributes=covered,
            entities=tuple(entities),
        )

    async def mark_suspects(self, observation_ids: Sequence[int]) -> None:
        """Mark the given observation rows as suspect.

        Args:
            observation_ids: The observation row ids to flag.
        """
        if not observation_ids:
            return
        session = transaction.current_session()
        await session.execute(
            sa.update(orm.ObservationEntity)
            .where(orm.ObservationEntity.id.in_(observation_ids))
            .values(is_suspect=True)
        )


async def _latest_previous(
    session: sa_asyncio.AsyncSession,
    entity_ids: Sequence[int],
    *,
    subscription_id: int,
    scan_id: int,
    non_suspect_only: bool,
) -> dict[int, orm.ObservationEntity]:
    if not entity_ids:
        return {}
    rank = (
        sa.func.row_number()
        .over(
            partition_by=orm.ObservationEntity.entity_id,
            order_by=(orm.ObservationEntity.observed_at.desc(), orm.ObservationEntity.id.desc()),
        )
        .label("rank")
    )
    statement = (
        sa.select(
            orm.ObservationEntity.id.label("observation_id"),
            orm.ObservationEntity.entity_id.label("entity_id"),
            rank,
        )
        .join(orm.ScanEntity, orm.ObservationEntity.scan_id == orm.ScanEntity.id)
        .where(
            orm.ObservationEntity.entity_id.in_(entity_ids),
            orm.ObservationEntity.scan_id != scan_id,
            orm.ScanEntity.subscription_id == subscription_id,
        )
    )
    if non_suspect_only:
        statement = statement.where(orm.ObservationEntity.is_suspect == sa.false())
    ranked = statement.subquery()
    observation_ids = (
        (await session.execute(sa.select(ranked.c.observation_id).where(ranked.c.rank == 1))).scalars().all()
    )
    if not observation_ids:
        return {}
    rows = await session.execute(sa.select(orm.ObservationEntity).where(orm.ObservationEntity.id.in_(observation_ids)))
    return {row.entity_id: row for row in rows.scalars()}


async def _values_by_observation(
    session: sa_asyncio.AsyncSession,
    observation_ids: Sequence[int],
) -> dict[int, model.ValueDict]:
    if not observation_ids:
        return {}
    rows = await session.execute(
        sa.select(orm.ObservationValueEntity, orm.AttributeEntity.code)
        .join(orm.AttributeEntity, orm.ObservationValueEntity.attribute_id == orm.AttributeEntity.id)
        .where(orm.ObservationValueEntity.observation_id.in_(observation_ids))
    )
    values: dict[int, model.ValueDict] = collections.defaultdict(dict)
    for row, code in rows.all():
        values[row.observation_id][code] = observation_model.TypedValue(
            money=row.money_value,
            area=row.area_value,
            integer=row.integer_value,
            text=row.text_value,
            enum=row.enum_value,
        )
    return values


def _snapshot_or_none(
    row: orm.ObservationEntity | None,
    values_by_observation: dict[int, model.ValueDict],
) -> model.ObservationSnapshot | None:
    if row is None:
        return None
    return _snapshot(row, values_by_observation.get(row.id, {}))


def _snapshot(
    row: orm.ObservationEntity,
    values: model.ValueMap,
) -> model.ObservationSnapshot:
    observed_at = row.observed_at
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=datetime.UTC)
    return model.ObservationSnapshot(
        id=row.id,
        observed_at=observed_at,
        is_suspect=bool(row.is_suspect),
        values=values,
    )

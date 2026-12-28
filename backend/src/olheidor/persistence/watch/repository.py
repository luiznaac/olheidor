"""SQLAlchemy adapters for the watch edit surface and its read models."""

from __future__ import annotations

import datetime
import decimal

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from olheidor.persistence.configuration import timestamps
from olheidor.persistence.configuration.transaction import current_session
from olheidor.persistence.observation import entity as orm
from olheidor.usecase.commons.exceptions import DataIntegrityError, ResourceNotFoundError
from olheidor.usecase.watch import model


def _from_db(instant: datetime.datetime) -> datetime.datetime:
    if instant.tzinfo is None:
        return instant.replace(tzinfo=datetime.UTC)
    return instant.astimezone(datetime.UTC)


def _as_decimal(value: model.ScalarValue) -> decimal.Decimal:
    if isinstance(value, decimal.Decimal):
        return value
    return decimal.Decimal(str(value))


def _as_int(value: model.ScalarValue) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    msg = f"expected an integer value, got {value!r}"
    raise DataIntegrityError(msg)


def _scalar_from(row: orm.CriterionEntity | orm.TriggerEntity) -> model.ScalarValue:
    if row.money_value is not None:
        return row.money_value
    if row.area_value is not None:
        return row.area_value
    if row.integer_value is not None:
        return row.integer_value
    if row.text_value is not None:
        return row.text_value
    if row.enum_value is not None:
        return row.enum_value
    msg = "stored row carries no typed value"
    raise DataIntegrityError(msg)


def _set_typed_value(
    row: orm.CriterionEntity | orm.TriggerEntity,
    attribute: orm.AttributeEntity,
    value: model.ScalarValue,
) -> None:
    if attribute.value_type == "money":
        row.money_value = _as_decimal(value)
    elif attribute.value_type == "area":
        row.area_value = _as_decimal(value)
    elif attribute.value_type == "integer":
        row.integer_value = _as_int(value)
    elif attribute.value_type == "text":
        row.text_value = str(value)
    elif attribute.value_type == "enum":
        row.enum_value = str(value)
    else:
        msg = f"unsupported attribute value type: {attribute.value_type}"
        raise DataIntegrityError(msg)


def _map_source(row: orm.SourceEntity) -> model.Source:
    return model.Source(id=row.id, slug=row.slug, name=row.name, platform=row.platform)


def _map_attribute(row: orm.AttributeEntity) -> model.Attribute:
    value_type = row.value_type
    if value_type not in model.VALUE_TYPES:
        msg = f"unsupported attribute value type: {value_type}"
        raise DataIntegrityError(msg)
    return model.Attribute(
        id=row.id,
        code=row.code,
        label=row.label,
        value_type=value_type,  # type: ignore[arg-type]
        unit=row.unit,
    )


def _map_criterion(row: orm.CriterionEntity, attribute_code: str) -> model.Criterion:
    operator = row.operator
    if operator not in model.OPERATORS:
        msg = f"unsupported criterion operator: {operator}"
        raise DataIntegrityError(msg)
    return model.Criterion(
        attribute=attribute_code,
        operator=operator,  # type: ignore[arg-type]
        value=_scalar_from(row),
    )


async def load_criteria(session: AsyncSession, revision_id: int) -> tuple[model.Criterion, ...]:
    """Load one watch revision's criteria in row order."""
    attribute_codes = await _attribute_codes(session)
    result = await session.execute(
        sa.select(orm.CriterionEntity)
        .where(orm.CriterionEntity.watch_revision_id == revision_id)
        .order_by(orm.CriterionEntity.id)
    )
    return tuple(_map_criterion(row, attribute_codes[row.attribute_id]) for row in result.scalars())


def _map_trigger(row: orm.TriggerEntity, attribute_code: str | None) -> model.Trigger:
    trigger_type = row.trigger_type
    if trigger_type not in model.TRIGGER_TYPES:
        msg = f"unsupported trigger type: {trigger_type}"
        raise DataIntegrityError(msg)
    if trigger_type == "new":
        return model.Trigger(type="new")
    value = None if row.percent_threshold is not None else _scalar_from(row)
    return model.Trigger(
        type=trigger_type,  # type: ignore[arg-type]
        attribute=attribute_code,
        percent=row.percent_threshold,
        value=value,
    )


async def _attribute_rows(session: AsyncSession) -> dict[str, orm.AttributeEntity]:
    result = await session.execute(sa.select(orm.AttributeEntity))
    return {row.code: row for row in result.scalars()}


async def _attribute_codes(session: AsyncSession) -> dict[int, str]:
    rows = await _attribute_rows(session)
    return {row.id: row.code for row in rows.values()}


async def _map_revision(
    session: AsyncSession,
    row: orm.WatchRevisionEntity,
    attributes_by_id: dict[int, str],
) -> model.WatchRevision:
    criterion_rows = await session.execute(
        sa.select(orm.CriterionEntity)
        .where(orm.CriterionEntity.watch_revision_id == row.id)
        .order_by(orm.CriterionEntity.id)
    )
    trigger_rows = await session.execute(
        sa.select(orm.TriggerEntity).where(orm.TriggerEntity.watch_revision_id == row.id).order_by(orm.TriggerEntity.id)
    )
    criteria = tuple(
        _map_criterion(criterion, attributes_by_id[criterion.attribute_id]) for criterion in criterion_rows.scalars()
    )
    triggers = tuple(
        _map_trigger(
            trigger,
            None if trigger.attribute_id is None else attributes_by_id[trigger.attribute_id],
        )
        for trigger in trigger_rows.scalars()
    )
    return model.WatchRevision(
        id=row.id,
        watch_id=row.watch_id,
        revision=row.revision,
        name=row.name,
        concern=row.concern,
        criteria=criteria,
        triggers=triggers,
        created_at=_from_db(row.created_at),
    )


async def _watch_names(session: AsyncSession, watch_ids: set[int]) -> dict[int, str]:
    if not watch_ids:
        return {}
    result = await session.execute(
        sa.select(orm.WatchRevisionEntity)
        .where(orm.WatchRevisionEntity.watch_id.in_(watch_ids))
        .order_by(orm.WatchRevisionEntity.watch_id, orm.WatchRevisionEntity.revision)
    )
    names: dict[int, str] = {}
    for revision in result.scalars():
        names[revision.watch_id] = revision.name
    return names


def _map_subscription(
    row: orm.SubscriptionEntity,
    *,
    watch_paused: bool,
    watch_name: str,
    source: orm.SourceEntity,
) -> model.Subscription:
    return model.Subscription(
        id=row.id,
        watch_id=row.watch_id,
        watch_name=watch_name,
        watch_paused=watch_paused,
        source_id=row.source_id,
        source_slug=source.slug,
        source_name=source.name,
        next_scan_at=_from_db(row.next_scan_at),
        retired_at=None if row.retired_at is None else _from_db(row.retired_at),
        created_at=_from_db(row.created_at),
    )


async def _load_watch(session: AsyncSession, watch_id: int) -> model.Watch:
    watch_row = await session.get(orm.WatchEntity, watch_id)
    if watch_row is None:
        raise ResourceNotFoundError("watch", str(watch_id))
    attributes_by_id = await _attribute_codes(session)
    revision_result = await session.execute(
        sa.select(orm.WatchRevisionEntity)
        .where(orm.WatchRevisionEntity.watch_id == watch_id)
        .order_by(orm.WatchRevisionEntity.revision.desc())
        .limit(1)
    )
    revision_row = revision_result.scalar_one_or_none()
    if revision_row is None:
        msg = f"watch {watch_id} has no revision"
        raise DataIntegrityError(msg)
    revision = await _map_revision(session, revision_row, attributes_by_id)

    subscription_result = await session.execute(
        sa.select(orm.SubscriptionEntity, orm.SourceEntity)
        .join(orm.SourceEntity, orm.SubscriptionEntity.source_id == orm.SourceEntity.id)
        .where(orm.SubscriptionEntity.watch_id == watch_id)
        .order_by(orm.SubscriptionEntity.id)
    )
    subscriptions = tuple(
        _map_subscription(row, watch_paused=watch_row.paused, watch_name=revision.name, source=source)
        for row, source in subscription_result.all()
    )
    return model.Watch(
        id=watch_row.id,
        paused=watch_row.paused,
        created_at=_from_db(watch_row.created_at),
        updated_at=_from_db(watch_row.updated_at),
        revision=revision,
        subscriptions=subscriptions,
    )


async def _write_revision(
    session: AsyncSession,
    watch_id: int,
    number: int,
    definition: model.WatchDefinition,
    *,
    now: datetime.datetime,
    attributes_by_code: dict[str, orm.AttributeEntity],
) -> None:
    revision_row = orm.WatchRevisionEntity(
        watch_id=watch_id,
        revision=number,
        name=definition.name,
        concern=definition.concern,
        created_at=now,
    )
    session.add(revision_row)
    await session.flush()

    for criterion in definition.criteria:
        criterion_attribute = attributes_by_code[criterion.attribute]
        criterion_row = orm.CriterionEntity(
            watch_revision_id=revision_row.id,
            attribute_id=criterion_attribute.id,
            operator=criterion.operator,
        )
        _set_typed_value(criterion_row, criterion_attribute, criterion.value)
        session.add(criterion_row)

    for trigger in definition.triggers:
        trigger_attribute = None if trigger.attribute is None else attributes_by_code[trigger.attribute]
        trigger_row = orm.TriggerEntity(
            watch_revision_id=revision_row.id,
            attribute_id=None if trigger_attribute is None else trigger_attribute.id,
            trigger_type=trigger.type,
            percent_threshold=trigger.percent,
        )
        if trigger_attribute is not None and trigger.value is not None:
            _set_typed_value(trigger_row, trigger_attribute, trigger.value)
        session.add(trigger_row)


async def _reconcile_sources(
    session: AsyncSession,
    watch_id: int,
    slugs: tuple[str, ...],
    *,
    now: datetime.datetime,
    next_scan_at: datetime.datetime,
) -> None:
    source_result = await session.execute(sa.select(orm.SourceEntity))
    sources_by_slug = {row.slug: row for row in source_result.scalars()}
    existing_result = await session.execute(
        sa.select(orm.SubscriptionEntity, orm.SourceEntity.slug)
        .join(orm.SourceEntity, orm.SubscriptionEntity.source_id == orm.SourceEntity.id)
        .where(orm.SubscriptionEntity.watch_id == watch_id)
    )
    existing = {slug: row for row, slug in existing_result.all()}
    desired = set(slugs)

    for slug in slugs:
        if slug in existing:
            row = existing[slug]
            if row.retired_at is not None:
                row.retired_at = None
                row.next_scan_at = now
            continue
        source = sources_by_slug[slug]
        session.add(
            orm.SubscriptionEntity(
                watch_id=watch_id,
                source_id=source.id,
                next_scan_at=next_scan_at,
                retired_at=None,
                created_at=now,
            )
        )

    for slug, row in existing.items():
        if slug not in desired and row.retired_at is None:
            row.retired_at = now


class CatalogRepository:
    async def list_sources(self) -> list[model.Source]:
        session = current_session()
        result = await session.execute(sa.select(orm.SourceEntity).order_by(orm.SourceEntity.id))
        return [_map_source(row) for row in result.scalars()]

    async def list_attributes(self) -> list[model.Attribute]:
        session = current_session()
        result = await session.execute(sa.select(orm.AttributeEntity).order_by(orm.AttributeEntity.id))
        return [_map_attribute(row) for row in result.scalars()]


class WatchRepository:
    async def list_watches(self) -> list[model.Watch]:
        session = current_session()
        result = await session.execute(sa.select(orm.WatchEntity.id).order_by(orm.WatchEntity.id))
        return [await _load_watch(session, watch_id) for watch_id in result.scalars()]

    async def get_watch(self, watch_id: int) -> model.Watch:
        return await _load_watch(current_session(), watch_id)

    async def create_watch(
        self,
        definition: model.WatchDefinition,
        *,
        now: datetime.datetime,
        next_scan_at: datetime.datetime,
    ) -> model.Watch:
        session = current_session()
        now_db = timestamps.to_db(now)
        watch_row = orm.WatchEntity(paused=False, created_at=now_db, updated_at=now_db)
        session.add(watch_row)
        await session.flush()
        attributes_by_code = await _attribute_rows(session)
        await _write_revision(session, watch_row.id, 1, definition, now=now_db, attributes_by_code=attributes_by_code)
        await _reconcile_sources(
            session,
            watch_row.id,
            definition.sources,
            now=now_db,
            next_scan_at=timestamps.to_db(next_scan_at),
        )
        await session.flush()
        return await _load_watch(session, watch_row.id)

    async def update_watch(
        self,
        watch_id: int,
        definition: model.WatchDefinition,
        *,
        now: datetime.datetime,
        next_scan_at: datetime.datetime,
    ) -> model.Watch:
        session = current_session()
        watch_row = await session.get(orm.WatchEntity, watch_id, with_for_update=True)
        if watch_row is None:
            raise ResourceNotFoundError("watch", str(watch_id))
        now_db = timestamps.to_db(now)
        latest_result = await session.execute(
            sa.select(sa.func.max(orm.WatchRevisionEntity.revision)).where(orm.WatchRevisionEntity.watch_id == watch_id)
        )
        latest = latest_result.scalar_one()
        if latest is None:
            msg = f"watch {watch_id} has no revision"
            raise DataIntegrityError(msg)
        attributes_by_code = await _attribute_rows(session)
        await _write_revision(
            session,
            watch_id,
            latest + 1,
            definition,
            now=now_db,
            attributes_by_code=attributes_by_code,
        )
        await _reconcile_sources(
            session,
            watch_id,
            definition.sources,
            now=now_db,
            next_scan_at=timestamps.to_db(next_scan_at),
        )
        watch_row.updated_at = now_db
        await session.flush()
        return await _load_watch(session, watch_id)

    async def set_paused(
        self,
        watch_id: int,
        paused: bool,
        *,
        now: datetime.datetime,
        rescan_at: datetime.datetime | None,
    ) -> model.Watch:
        session = current_session()
        watch_row = await session.get(orm.WatchEntity, watch_id, with_for_update=True)
        if watch_row is None:
            raise ResourceNotFoundError("watch", str(watch_id))
        watch_row.paused = paused
        watch_row.updated_at = timestamps.to_db(now)
        if rescan_at is not None:
            await session.execute(
                sa.update(orm.SubscriptionEntity)
                .where(
                    orm.SubscriptionEntity.watch_id == watch_id,
                    orm.SubscriptionEntity.retired_at.is_(None),
                )
                .values(next_scan_at=timestamps.to_db(rescan_at))
            )
        await session.flush()
        return await _load_watch(session, watch_id)

    async def list_revisions(self, watch_id: int) -> list[model.WatchRevision]:
        session = current_session()
        if await session.get(orm.WatchEntity, watch_id) is None:
            raise ResourceNotFoundError("watch", str(watch_id))
        attributes_by_id = await _attribute_codes(session)
        result = await session.execute(
            sa.select(orm.WatchRevisionEntity)
            .where(orm.WatchRevisionEntity.watch_id == watch_id)
            .order_by(orm.WatchRevisionEntity.revision)
        )
        return [await _map_revision(session, row, attributes_by_id) for row in result.scalars()]

    async def get_revision(self, revision_id: int) -> model.WatchRevision:
        session = current_session()
        row = await session.get(orm.WatchRevisionEntity, revision_id)
        if row is None:
            raise ResourceNotFoundError("watch_revision", str(revision_id))
        attributes_by_id = await _attribute_codes(session)
        return await _map_revision(session, row, attributes_by_id)


class SubscriptionRepository:
    async def list_subscriptions(self) -> list[model.Subscription]:
        session = current_session()
        result = await session.execute(
            sa.select(orm.SubscriptionEntity, orm.SourceEntity, orm.WatchEntity)
            .join(orm.SourceEntity, orm.SubscriptionEntity.source_id == orm.SourceEntity.id)
            .join(orm.WatchEntity, orm.SubscriptionEntity.watch_id == orm.WatchEntity.id)
            .order_by(orm.SubscriptionEntity.id)
        )
        rows = result.all()
        names = await _watch_names(session, {watch.id for _, _, watch in rows})
        return [
            _map_subscription(
                subscription,
                watch_paused=watch.paused,
                watch_name=names[watch.id],
                source=source,
            )
            for subscription, source, watch in rows
        ]

    async def get_subscription(self, subscription_id: int) -> model.Subscription:
        session = current_session()
        result = await session.execute(
            sa.select(orm.SubscriptionEntity, orm.SourceEntity, orm.WatchEntity)
            .join(orm.SourceEntity, orm.SubscriptionEntity.source_id == orm.SourceEntity.id)
            .join(orm.WatchEntity, orm.SubscriptionEntity.watch_id == orm.WatchEntity.id)
            .where(orm.SubscriptionEntity.id == subscription_id)
        )
        row = result.first()
        if row is None:
            raise ResourceNotFoundError("subscription", str(subscription_id))
        subscription, source, watch = row
        names = await _watch_names(session, {watch.id})
        return _map_subscription(
            subscription,
            watch_paused=watch.paused,
            watch_name=names[watch.id],
            source=source,
        )

    async def retire_subscription(self, subscription_id: int, *, now: datetime.datetime) -> model.Subscription:
        session = current_session()
        row = await session.get(orm.SubscriptionEntity, subscription_id, with_for_update=True)
        if row is None:
            raise ResourceNotFoundError("subscription", str(subscription_id))
        if row.retired_at is None:
            row.retired_at = timestamps.to_db(now)
            await session.flush()
        return await self.get_subscription(subscription_id)

    async def resume_subscription(self, subscription_id: int, *, now: datetime.datetime) -> model.Subscription:
        session = current_session()
        row = await session.get(orm.SubscriptionEntity, subscription_id, with_for_update=True)
        if row is None:
            raise ResourceNotFoundError("subscription", str(subscription_id))
        if row.retired_at is not None:
            row.retired_at = None
            row.next_scan_at = timestamps.to_db(now)
            await session.flush()
        return await self.get_subscription(subscription_id)


class ScanRepository:
    async def list_scans(self, subscription_id: int | None = None) -> list[model.Scan]:
        session = current_session()
        statement = (
            sa.select(orm.ScanEntity, orm.SubscriptionEntity, orm.SourceEntity)
            .join(orm.SubscriptionEntity, orm.ScanEntity.subscription_id == orm.SubscriptionEntity.id)
            .join(orm.SourceEntity, orm.SubscriptionEntity.source_id == orm.SourceEntity.id)
        )
        if subscription_id is not None:
            statement = statement.where(orm.ScanEntity.subscription_id == subscription_id)
        statement = statement.order_by(orm.ScanEntity.started_at.desc(), orm.ScanEntity.id.desc())
        result = await session.execute(statement)
        rows = result.all()
        names = await _watch_names(session, {subscription.watch_id for _, subscription, _ in rows})
        return [
            model.Scan(
                id=scan.id,
                subscription_id=subscription.id,
                watch_id=subscription.watch_id,
                watch_name=names[subscription.watch_id],
                source_slug=source.slug,
                started_at=_from_db(scan.started_at),
                finished_at=None if scan.finished_at is None else _from_db(scan.finished_at),
                duration_ms=scan.duration_ms,
                status=scan.status,
                coverage=scan.coverage,
                hit_count=scan.hit_count,
                error_message=scan.error_message,
            )
            for scan, subscription, source in rows
        ]

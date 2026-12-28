"""SQLAlchemy adapter for the sweep repository port."""

from __future__ import annotations

import datetime

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from olheidor.persistence.configuration import timestamps
from olheidor.persistence.configuration.transaction import current_session
from olheidor.persistence.observation import entity as orm
from olheidor.persistence.watch import repository as watch_repository
from olheidor.usecase.commons import exceptions
from olheidor.usecase.observation import model as observation_model
from olheidor.usecase.sweep import model


def _duration_ms(started_at: datetime.datetime, finished_at: datetime.datetime) -> int:
    return max(0, int((finished_at - started_at).total_seconds() * 1000))


class SqlAlchemySweepRepository:
    async def close_stale_running_scans(self, now: datetime.datetime) -> int:
        """Close every leftover RUNNING scan as FAILURE.

        Args:
            now: The sweep tick time stamped as the stale scans' finish.

        Returns:
            The number of stale RUNNING scans closed.
        """
        session = current_session()
        return await _close_stale_running(session, timestamps.to_db(now))

    async def list_due_subscriptions(self, now: datetime.datetime) -> list[model.DueSubscription]:
        """Return active, unretired subscriptions whose scan clock is due.

        Args:
            now: The sweep tick time compared against each next scan clock.

        Returns:
            The due subscriptions in id order.
        """
        session = current_session()
        latest_revision = (
            sa.select(sa.func.max(orm.WatchRevisionEntity.revision))
            .where(orm.WatchRevisionEntity.watch_id == orm.WatchEntity.id)
            .correlate(orm.WatchEntity)
            .scalar_subquery()
        )
        result = await session.execute(
            sa.select(orm.SubscriptionEntity, orm.SourceEntity, orm.WatchRevisionEntity)
            .join(orm.WatchEntity, orm.SubscriptionEntity.watch_id == orm.WatchEntity.id)
            .join(
                orm.WatchRevisionEntity,
                sa.and_(
                    orm.WatchRevisionEntity.watch_id == orm.WatchEntity.id,
                    orm.WatchRevisionEntity.revision == latest_revision,
                ),
            )
            .join(orm.SourceEntity, orm.SubscriptionEntity.source_id == orm.SourceEntity.id)
            .where(
                orm.WatchEntity.paused == sa.false(),
                orm.SubscriptionEntity.retired_at.is_(None),
                orm.SubscriptionEntity.next_scan_at <= timestamps.to_db(now),
            )
            .order_by(orm.SubscriptionEntity.id)
        )
        return [
            model.DueSubscription(
                id=subscription.id,
                watch_id=subscription.watch_id,
                watch_name=revision.name,
                source=observation_model.SourceDescriptor(
                    slug=source.slug,
                    name=source.name,
                    platform=source.platform,
                ),
                criteria=await watch_repository.load_criteria(session, revision.id),
            )
            for subscription, source, revision in result.all()
        ]

    async def begin_scan(self, subscription_id: int, *, now: datetime.datetime) -> int:
        """Close stale RUNNING scans for the subscription, then spawn one RUNNING scan.

        Args:
            subscription_id: The subscription the scan belongs to.
            now: The scan's start time and the stale closure's finish time.

        Returns:
            The newly spawned scan's row id.
        """
        session = current_session()
        now_db = timestamps.to_db(now)
        await _close_stale_running(session, now_db, subscription_id=subscription_id)
        scan = orm.ScanEntity(
            subscription_id=subscription_id,
            started_at=now_db,
            status=model.ScanStatus.RUNNING.value,
            hit_count=0,
        )
        session.add(scan)
        await session.flush()
        return scan.id

    async def finish_scan(
        self,
        scan_id: int,
        subscription_id: int,
        *,
        finished_at: datetime.datetime,
        next_scan_at: datetime.datetime,
        status: model.ScanStatus,
        coverage: model.Coverage,
        hit_count: int,
        error_message: str | None,
    ) -> None:
        """Close the scan with its outcome and move the subscription's scan clock.

        Args:
            scan_id: The scan row being finished.
            subscription_id: The subscription whose next scan clock moves.
            finished_at: The finish time used for the duration.
            next_scan_at: The subscription's next due time.
            status: SUCCESS or FAILURE.
            coverage: COMPLETE or PARTIAL.
            hit_count: How many hits the scan produced.
            error_message: The failure detail, or None on success.

        Raises:
            ResourceNotFoundError: If the scan or subscription row is missing.
        """
        session = current_session()
        finished_db = timestamps.to_db(finished_at)
        scan = await session.get(orm.ScanEntity, scan_id, with_for_update=True)
        if scan is None:
            raise exceptions.ResourceNotFoundError("scan", str(scan_id))
        if scan.status != model.ScanStatus.RUNNING.value:
            return
        scan.status = status.value
        scan.coverage = coverage.value
        scan.hit_count = hit_count
        scan.error_message = error_message
        scan.finished_at = finished_db
        scan.duration_ms = _duration_ms(scan.started_at, finished_db)
        subscription = await session.get(orm.SubscriptionEntity, subscription_id, with_for_update=True)
        if subscription is None:
            raise exceptions.ResourceNotFoundError("subscription", str(subscription_id))
        subscription.next_scan_at = timestamps.to_db(next_scan_at)


async def _close_stale_running(
    session: AsyncSession,
    now_db: datetime.datetime,
    *,
    subscription_id: int | None = None,
) -> int:
    statement = sa.select(orm.ScanEntity).where(orm.ScanEntity.status == model.ScanStatus.RUNNING.value)
    if subscription_id is not None:
        statement = statement.where(orm.ScanEntity.subscription_id == subscription_id)
    result = await session.execute(statement.with_for_update())
    closed = 0
    for stale in result.scalars():
        stale.status = model.ScanStatus.FAILURE.value
        stale.coverage = model.Coverage.PARTIAL.value
        stale.error_message = model.STALE_SCAN_ERROR
        stale.finished_at = now_db
        stale.duration_ms = _duration_ms(stale.started_at, now_db)
        closed += 1
    return closed

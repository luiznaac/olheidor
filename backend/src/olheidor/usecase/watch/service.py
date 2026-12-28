"""Watch editing service: revisions, source reconciliation and pause/retire/resume state."""

from __future__ import annotations

from olheidor.usecase.commons.time import IClock
from olheidor.usecase.configuration.transaction import ITransactionTemplate
from olheidor.usecase.watch import gateway, model, validation


class WatchService:
    def __init__(
        self,
        *,
        watches: gateway.IWatchRepository,
        subscriptions: gateway.ISubscriptionRepository,
        scans: gateway.IScanRepository,
        catalog: gateway.ICatalogRepository,
        transactions: ITransactionTemplate,
        clock: IClock,
    ) -> None:
        self._watches = watches
        self._subscriptions = subscriptions
        self._scans = scans
        self._catalog = catalog
        self._transactions = transactions
        self._clock = clock

    async def list_watches(self) -> list[model.Watch]:
        return await self._transactions.execute(self._watches.list_watches)

    async def get_watch(self, watch_id: int) -> model.Watch:
        return await self._transactions.execute(lambda: self._watches.get_watch(watch_id))

    async def create_watch(self, definition: model.WatchDefinition) -> model.Watch:
        async def block() -> model.Watch:
            normalized = await self._normalize(definition)
            now = self._clock.now()
            return await self._watches.create_watch(
                normalized,
                now=now,
                next_scan_at=model.next_daily_scan(now),
            )

        return await self._transactions.execute(block)

    async def update_watch(self, watch_id: int, definition: model.WatchDefinition) -> model.Watch:
        async def block() -> model.Watch:
            normalized = await self._normalize(definition)
            now = self._clock.now()
            return await self._watches.update_watch(
                watch_id,
                normalized,
                now=now,
                next_scan_at=model.next_daily_scan(now),
            )

        return await self._transactions.execute(block)

    async def pause_watch(self, watch_id: int) -> model.Watch:
        async def block() -> model.Watch:
            return await self._watches.set_paused(watch_id, True, now=self._clock.now(), rescan_at=None)

        return await self._transactions.execute(block)

    async def resume_watch(self, watch_id: int) -> model.Watch:
        async def block() -> model.Watch:
            now = self._clock.now()
            return await self._watches.set_paused(watch_id, False, now=now, rescan_at=now)

        return await self._transactions.execute(block)

    async def list_revisions(self, watch_id: int) -> list[model.WatchRevision]:
        return await self._transactions.execute(lambda: self._watches.list_revisions(watch_id))

    async def get_revision(self, revision_id: int) -> model.WatchRevision:
        return await self._transactions.execute(lambda: self._watches.get_revision(revision_id))

    async def list_subscriptions(self) -> list[model.Subscription]:
        return await self._transactions.execute(self._subscriptions.list_subscriptions)

    async def get_subscription(self, subscription_id: int) -> model.Subscription:
        return await self._transactions.execute(lambda: self._subscriptions.get_subscription(subscription_id))

    async def retire_subscription(self, subscription_id: int) -> model.Subscription:
        async def block() -> model.Subscription:
            return await self._subscriptions.retire_subscription(subscription_id, now=self._clock.now())

        return await self._transactions.execute(block)

    async def resume_subscription(self, subscription_id: int) -> model.Subscription:
        async def block() -> model.Subscription:
            return await self._subscriptions.resume_subscription(subscription_id, now=self._clock.now())

        return await self._transactions.execute(block)

    async def list_scans(self, subscription_id: int | None = None) -> list[model.Scan]:
        return await self._transactions.execute(lambda: self._scans.list_scans(subscription_id))

    async def list_sources(self) -> list[model.Source]:
        return await self._transactions.execute(self._catalog.list_sources)

    async def list_attributes(self) -> list[model.Attribute]:
        return await self._transactions.execute(self._catalog.list_attributes)

    async def _normalize(self, definition: model.WatchDefinition) -> model.WatchDefinition:
        sources = await self._catalog.list_sources()
        attributes = await self._catalog.list_attributes()
        return validation.normalize_definition(definition, sources=sources, attributes=attributes)

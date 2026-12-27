"""Outbound ports for the watch edit surface and its read models."""

from __future__ import annotations

import datetime
from typing import Protocol

from olheidor.usecase.watch import model


class ICatalogRepository(Protocol):
    async def list_sources(self) -> list[model.Source]: ...

    async def list_attributes(self) -> list[model.Attribute]: ...


class IWatchRepository(Protocol):
    async def list_watches(self) -> list[model.Watch]: ...

    async def get_watch(self, watch_id: int) -> model.Watch: ...

    async def create_watch(
        self,
        definition: model.WatchDefinition,
        *,
        now: datetime.datetime,
        next_scan_at: datetime.datetime,
    ) -> model.Watch: ...

    async def update_watch(
        self,
        watch_id: int,
        definition: model.WatchDefinition,
        *,
        now: datetime.datetime,
        next_scan_at: datetime.datetime,
    ) -> model.Watch: ...

    async def set_paused(
        self,
        watch_id: int,
        paused: bool,
        *,
        now: datetime.datetime,
        rescan_at: datetime.datetime | None,
    ) -> model.Watch: ...

    async def list_revisions(self, watch_id: int) -> list[model.WatchRevision]: ...

    async def get_revision(self, revision_id: int) -> model.WatchRevision: ...


class ISubscriptionRepository(Protocol):
    async def list_subscriptions(self) -> list[model.Subscription]: ...

    async def get_subscription(self, subscription_id: int) -> model.Subscription: ...

    async def retire_subscription(self, subscription_id: int, *, now: datetime.datetime) -> model.Subscription: ...

    async def resume_subscription(self, subscription_id: int, *, now: datetime.datetime) -> model.Subscription: ...


class IScanRepository(Protocol):
    async def list_scans(self, subscription_id: int | None = None) -> list[model.Scan]: ...

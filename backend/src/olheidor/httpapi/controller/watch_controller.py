"""Watch editing endpoints: watches, revisions, subscriptions, scans and catalog reads."""

from __future__ import annotations

from fastapi import APIRouter, status

from olheidor.httpapi.schema import (
    AttributeResponse,
    ScanResponse,
    SourceResponse,
    SubscriptionResponse,
    WatchRequest,
    WatchResponse,
    WatchRevisionResponse,
)
from olheidor.usecase.watch.service import WatchService


class WatchController:
    def __init__(self, service: WatchService) -> None:
        self._service = service

    def router(self) -> APIRouter:
        router = APIRouter(tags=["watches"])

        @router.get("/sources")
        async def list_sources() -> list[SourceResponse]:
            return [SourceResponse.from_domain(source) for source in await self._service.list_sources()]

        @router.get("/attributes")
        async def list_attributes() -> list[AttributeResponse]:
            return [AttributeResponse.from_domain(attribute) for attribute in await self._service.list_attributes()]

        @router.get("/watches")
        async def list_watches() -> list[WatchResponse]:
            return [WatchResponse.from_domain(watch) for watch in await self._service.list_watches()]

        @router.post("/watches", status_code=status.HTTP_201_CREATED)
        async def create_watch(request: WatchRequest) -> WatchResponse:
            watch = await self._service.create_watch(request.to_domain())
            return WatchResponse.from_domain(watch)

        @router.get("/watches/{watch_id}")
        async def get_watch(watch_id: int) -> WatchResponse:
            return WatchResponse.from_domain(await self._service.get_watch(watch_id))

        @router.put("/watches/{watch_id}")
        async def update_watch(watch_id: int, request: WatchRequest) -> WatchResponse:
            watch = await self._service.update_watch(watch_id, request.to_domain())
            return WatchResponse.from_domain(watch)

        @router.post("/watches/{watch_id}/pause")
        async def pause_watch(watch_id: int) -> WatchResponse:
            return WatchResponse.from_domain(await self._service.pause_watch(watch_id))

        @router.post("/watches/{watch_id}/resume")
        async def resume_watch(watch_id: int) -> WatchResponse:
            return WatchResponse.from_domain(await self._service.resume_watch(watch_id))

        @router.get("/watches/{watch_id}/revisions")
        async def list_revisions(watch_id: int) -> list[WatchRevisionResponse]:
            revisions = await self._service.list_revisions(watch_id)
            return [WatchRevisionResponse.from_domain(revision) for revision in revisions]

        @router.get("/watch-revisions/{revision_id}")
        async def get_revision(revision_id: int) -> WatchRevisionResponse:
            return WatchRevisionResponse.from_domain(await self._service.get_revision(revision_id))

        @router.get("/subscriptions")
        async def list_subscriptions() -> list[SubscriptionResponse]:
            subscriptions = await self._service.list_subscriptions()
            return [SubscriptionResponse.from_domain(subscription) for subscription in subscriptions]

        @router.get("/subscriptions/{subscription_id}")
        async def get_subscription(subscription_id: int) -> SubscriptionResponse:
            return SubscriptionResponse.from_domain(await self._service.get_subscription(subscription_id))

        @router.post("/subscriptions/{subscription_id}/retire")
        async def retire_subscription(subscription_id: int) -> SubscriptionResponse:
            subscription = await self._service.retire_subscription(subscription_id)
            return SubscriptionResponse.from_domain(subscription)

        @router.post("/subscriptions/{subscription_id}/resume")
        async def resume_subscription(subscription_id: int) -> SubscriptionResponse:
            subscription = await self._service.resume_subscription(subscription_id)
            return SubscriptionResponse.from_domain(subscription)

        @router.get("/scans")
        async def list_scans(subscription_id: int | None = None) -> list[ScanResponse]:
            scans = await self._service.list_scans(subscription_id)
            return [ScanResponse.from_domain(scan) for scan in scans]

        return router

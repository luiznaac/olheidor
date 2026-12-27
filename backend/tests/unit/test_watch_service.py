"""Service contract: revisions, validation, source reconciliation and state changes."""

from __future__ import annotations

import datetime
import decimal

import pytest

from olheidor.usecase.commons.exceptions import InvalidArgumentError, ResourceNotFoundError
from olheidor.usecase.watch import model
from olheidor.usecase.watch.service import WatchService

NOW = datetime.datetime(2026, 12, 27, 5, 0, tzinfo=datetime.UTC)


class MutableClock:
    def __init__(self, instant: datetime.datetime) -> None:
        self.instant = instant

    def now(self) -> datetime.datetime:
        return self.instant


class FakeTransaction:
    async def execute(self, block):  # type: ignore[no-untyped-def]
        return await block()


class FakeCatalog:
    def __init__(self) -> None:
        self.attributes = [
            model.Attribute(id=1, code="price", label="Price", value_type="money", unit="BRL"),
            model.Attribute(id=2, code="rooms", label="Rooms", value_type="integer", unit=None),
            model.Attribute(id=3, code="neighbourhood", label="Neighbourhood", value_type="enum", unit=None),
        ]
        self.sources = [
            model.Source(id=1, slug="shop-a", name="Shop A", platform="nuvemshop"),
            model.Source(id=2, slug="shop-b", name="Shop B", platform="vtex"),
            model.Source(id=3, slug="shop-c", name="Shop C", platform="custom"),
        ]

    async def list_sources(self) -> list[model.Source]:
        return list(self.sources)

    async def list_attributes(self) -> list[model.Attribute]:
        return list(self.attributes)


class FakeWatches:
    def __init__(self) -> None:
        self.watches: dict[int, dict[str, object]] = {}
        self.revisions: list[model.WatchRevision] = []
        self.subscriptions: dict[int, dict[str, object]] = {}
        self.next_watch_id = 1
        self.next_revision_id = 1
        self.next_subscription_id = 1

    def _revision_for(self, watch_id: int) -> model.WatchRevision:
        revisions = [r for r in self.revisions if r.watch_id == watch_id]
        return revisions[-1]

    def _sub_for(self, watch_id: int) -> tuple[model.Subscription, ...]:
        watch = self.watches[watch_id]
        revision = self._revision_for(watch_id)
        rows = []
        for sub in self.subscriptions.values():
            if sub["watch_id"] != watch_id:
                continue
            source = sub["source"]
            rows.append(
                model.Subscription(
                    id=sub["id"],
                    watch_id=watch_id,
                    watch_name=revision.name,
                    watch_paused=bool(watch["paused"]),
                    source_id=source.id,
                    source_slug=source.slug,
                    source_name=source.name,
                    next_scan_at=sub["next_scan_at"],
                    retired_at=sub["retired_at"],
                    created_at=sub["created_at"],
                )
            )
        return tuple(rows)

    def _build(self, watch_id: int) -> model.Watch:
        watch = self.watches[watch_id]
        return model.Watch(
            id=watch_id,
            paused=bool(watch["paused"]),
            created_at=watch["created_at"],
            updated_at=watch["updated_at"],
            revision=self._revision_for(watch_id),
            subscriptions=self._sub_for(watch_id),
        )

    def _add_revision(self, watch_id: int, number: int, definition: model.WatchDefinition, now):
        revision = model.WatchRevision(
            id=self.next_revision_id,
            watch_id=watch_id,
            revision=number,
            name=definition.name,
            concern=definition.concern,
            criteria=definition.criteria,
            triggers=definition.triggers,
            created_at=now,
        )
        self.next_revision_id += 1
        self.revisions.append(revision)
        return revision

    def _reconcile(self, watch_id: int, slugs: tuple[str, ...], *, now, next_scan_at):
        catalog = FakeCatalog()
        sources = {s.slug: s for s in catalog.sources}
        existing = {sub["source"].slug: sub for sub in self.subscriptions.values() if sub["watch_id"] == watch_id}
        for slug in slugs:
            if slug in existing:
                sub = existing[slug]
                if sub["retired_at"] is not None:
                    sub["retired_at"] = None
                    sub["next_scan_at"] = now
                continue
            sub_id = self.next_subscription_id
            self.next_subscription_id += 1
            self.subscriptions[sub_id] = {
                "id": sub_id,
                "watch_id": watch_id,
                "source": sources[slug],
                "next_scan_at": next_scan_at,
                "retired_at": None,
                "created_at": now,
            }
        for slug, sub in existing.items():
            if slug not in slugs and sub["retired_at"] is None:
                sub["retired_at"] = now

    async def list_watches(self):
        return [self._build(wid) for wid in sorted(self.watches)]

    async def get_watch(self, watch_id: int):
        if watch_id not in self.watches:
            raise ResourceNotFoundError("watch", str(watch_id))
        return self._build(watch_id)

    async def create_watch(self, definition, *, now, next_scan_at):
        watch_id = self.next_watch_id
        self.next_watch_id += 1
        self.watches[watch_id] = {"paused": False, "created_at": now, "updated_at": now}
        self._add_revision(watch_id, 1, definition, now)
        self._reconcile(watch_id, definition.sources, now=now, next_scan_at=next_scan_at)
        return self._build(watch_id)

    async def update_watch(self, watch_id: int, definition, *, now, next_scan_at):
        if watch_id not in self.watches:
            raise ResourceNotFoundError("watch", str(watch_id))
        number = self._revision_for(watch_id).revision + 1
        self._add_revision(watch_id, number, definition, now)
        self._reconcile(watch_id, definition.sources, now=now, next_scan_at=next_scan_at)
        self.watches[watch_id]["updated_at"] = now
        return self._build(watch_id)

    async def set_paused(self, watch_id: int, paused: bool, *, now, rescan_at):
        if watch_id not in self.watches:
            raise ResourceNotFoundError("watch", str(watch_id))
        self.watches[watch_id]["paused"] = paused
        self.watches[watch_id]["updated_at"] = now
        if rescan_at is not None:
            for sub in self.subscriptions.values():
                if sub["watch_id"] == watch_id and sub["retired_at"] is None:
                    sub["next_scan_at"] = rescan_at
        return self._build(watch_id)

    async def list_revisions(self, watch_id: int):
        if watch_id not in self.watches:
            raise ResourceNotFoundError("watch", str(watch_id))
        return [r for r in self.revisions if r.watch_id == watch_id]

    async def get_revision(self, revision_id: int):
        for revision in self.revisions:
            if revision.id == revision_id:
                return revision
        raise ResourceNotFoundError("watch_revision", str(revision_id))


class FakeSubscriptions:
    def __init__(self, watches: FakeWatches) -> None:
        self._watches = watches

    def _build(self, sub_id: int) -> model.Subscription:
        sub = self._watches.subscriptions[sub_id]
        watch_id = sub["watch_id"]
        watch = self._watches.watches[watch_id]
        revision = self._watches._revision_for(watch_id)
        source = sub["source"]
        return model.Subscription(
            id=sub_id,
            watch_id=watch_id,
            watch_name=revision.name,
            watch_paused=bool(watch["paused"]),
            source_id=source.id,
            source_slug=source.slug,
            source_name=source.name,
            next_scan_at=sub["next_scan_at"],
            retired_at=sub["retired_at"],
            created_at=sub["created_at"],
        )

    async def list_subscriptions(self):
        return [self._build(sid) for sid in sorted(self._watches.subscriptions)]

    async def get_subscription(self, subscription_id: int):
        if subscription_id not in self._watches.subscriptions:
            raise ResourceNotFoundError("subscription", str(subscription_id))
        return self._build(subscription_id)

    async def retire_subscription(self, subscription_id: int, *, now):
        if subscription_id not in self._watches.subscriptions:
            raise ResourceNotFoundError("subscription", str(subscription_id))
        sub = self._watches.subscriptions[subscription_id]
        if sub["retired_at"] is None:
            sub["retired_at"] = now
        return self._build(subscription_id)

    async def resume_subscription(self, subscription_id: int, *, now):
        if subscription_id not in self._watches.subscriptions:
            raise ResourceNotFoundError("subscription", str(subscription_id))
        sub = self._watches.subscriptions[subscription_id]
        if sub["retired_at"] is not None:
            sub["retired_at"] = None
            sub["next_scan_at"] = now
        return self._build(subscription_id)


class FakeScans:
    def __init__(self) -> None:
        self.rows: list[model.Scan] = []

    async def list_scans(self, subscription_id: int | None = None):
        if subscription_id is None:
            return list(self.rows)
        return [row for row in self.rows if row.subscription_id == subscription_id]


def _service(now: datetime.datetime = NOW) -> tuple[WatchService, FakeWatches, FakeScans, MutableClock]:
    watches = FakeWatches()
    subscriptions = FakeSubscriptions(watches)
    scans = FakeScans()
    clock = MutableClock(now)
    service = WatchService(
        watches=watches,
        subscriptions=subscriptions,
        scans=scans,
        catalog=FakeCatalog(),
        transactions=FakeTransaction(),
        clock=clock,
    )
    return service, watches, scans, clock


def _definition(**overrides: object) -> model.WatchDefinition:
    values: dict[str, object] = {
        "name": "Coffee beans",
        "concern": "coffee",
        "criteria": (model.Criterion(attribute="price", operator="lte", value=decimal.Decimal("80")),),
        "triggers": (model.Trigger(type="new"),),
        "sources": ("shop-a",),
    }
    values.update(overrides)
    return model.WatchDefinition(**values)  # type: ignore[arg-type]


async def test_create_watch_stores_first_revision_and_daily_scan_subscription() -> None:
    service, _, _, _ = _service()

    watch = await service.create_watch(_definition())

    assert watch.id == 1
    assert watch.paused is False
    assert watch.revision.revision == 1
    assert watch.revision.created_at == NOW
    assert watch.revision.criteria == (model.Criterion(attribute="price", operator="lte", value=decimal.Decimal("80")),)
    assert watch.revision.triggers == (model.Trigger(type="new"),)
    assert len(watch.subscriptions) == 1
    subscription = watch.subscriptions[0]
    assert subscription.source_slug == "shop-a"
    assert subscription.state == "active"
    assert subscription.next_scan_at == datetime.datetime(2026, 12, 27, 6, 0, tzinfo=datetime.UTC)


async def test_every_edit_appends_a_revision_and_reconciles_sources() -> None:
    service, _, _, clock = _service()
    created = await service.create_watch(_definition(sources=("shop-a", "shop-b")))
    shop_b_next_scan = created.subscriptions[1].next_scan_at
    clock.instant = datetime.datetime(2026, 12, 28, 10, 0, tzinfo=datetime.UTC)

    edited = await service.update_watch(
        created.id,
        _definition(name="Single origin", sources=("shop-b", "shop-c")),
    )

    assert edited.revision.revision == 2
    assert edited.revision.name == "Single origin"
    assert edited.revision.created_at == clock.instant
    by_slug = {sub.source_slug: sub for sub in edited.subscriptions}
    assert by_slug["shop-a"].state == "retired"
    assert by_slug["shop-a"].retired_at == clock.instant
    assert by_slug["shop-b"].state == "active"
    assert by_slug["shop-b"].next_scan_at == shop_b_next_scan
    assert by_slug["shop-c"].state == "active"
    assert by_slug["shop-c"].next_scan_at == datetime.datetime(2026, 12, 29, 6, 0, tzinfo=datetime.UTC)

    revisions = await service.list_revisions(created.id)
    assert [revision.revision for revision in revisions] == [1, 2]
    reread = await service.get_revision(revisions[0].id)
    assert reread.name == "Coffee beans"
    assert reread.created_at == NOW

    clock.instant = datetime.datetime(2026, 12, 28, 11, 0, tzinfo=datetime.UTC)
    recurring = await service.update_watch(
        created.id,
        _definition(name="Single origin", sources=("shop-a", "shop-b", "shop-c")),
    )
    by_slug = {sub.source_slug: sub for sub in recurring.subscriptions}
    assert by_slug["shop-a"].state == "active"
    assert by_slug["shop-a"].retired_at is None
    assert by_slug["shop-a"].next_scan_at == clock.instant


async def test_pause_freezes_and_resume_scans_at_once_without_touching_retired_sources() -> None:
    service, _, _, clock = _service()
    created = await service.create_watch(_definition(sources=("shop-a", "shop-b")))
    await service.retire_subscription(created.subscriptions[1].id)
    clock.instant = datetime.datetime(2026, 12, 28, 9, 0, tzinfo=datetime.UTC)

    paused = await service.pause_watch(created.id)

    assert paused.paused is True
    by_slug = {sub.source_slug: sub for sub in paused.subscriptions}
    assert by_slug["shop-a"].state == "paused"
    assert by_slug["shop-a"].next_scan_at == datetime.datetime(2026, 12, 27, 6, 0, tzinfo=datetime.UTC)
    assert by_slug["shop-b"].state == "retired"

    clock.instant = datetime.datetime(2026, 12, 28, 12, 0, tzinfo=datetime.UTC)
    resumed = await service.resume_watch(created.id)

    assert resumed.paused is False
    by_slug = {sub.source_slug: sub for sub in resumed.subscriptions}
    assert by_slug["shop-a"].state == "active"
    assert by_slug["shop-a"].next_scan_at == clock.instant
    assert by_slug["shop-b"].state == "retired"
    assert by_slug["shop-b"].next_scan_at == datetime.datetime(2026, 12, 27, 6, 0, tzinfo=datetime.UTC)


async def test_retire_and_resume_subscription_state_and_next_scan_at() -> None:
    service, _, _, clock = _service()
    created = await service.create_watch(_definition())
    subscription_id = created.subscriptions[0].id
    clock.instant = datetime.datetime(2026, 12, 28, 9, 15, tzinfo=datetime.UTC)

    retired = await service.retire_subscription(subscription_id)
    assert retired.state == "retired"
    assert retired.retired_at == clock.instant
    assert retired.next_scan_at == datetime.datetime(2026, 12, 27, 6, 0, tzinfo=datetime.UTC)

    listed = await service.list_subscriptions()
    assert [sub.id for sub in listed] == [subscription_id]
    assert listed[0].next_scan_at == datetime.datetime(2026, 12, 27, 6, 0, tzinfo=datetime.UTC)

    clock.instant = datetime.datetime(2026, 12, 28, 9, 30, tzinfo=datetime.UTC)
    resumed = await service.resume_subscription(subscription_id)
    assert resumed.state == "active"
    assert resumed.retired_at is None
    assert resumed.next_scan_at == clock.instant
    assert (await service.get_subscription(subscription_id)).state == "active"


async def test_reads_sources_attributes_and_scans() -> None:
    service, _, scans, _ = _service()
    scans.rows.append(
        model.Scan(
            id=1,
            subscription_id=2,
            watch_id=1,
            watch_name="Coffee beans",
            source_slug="shop-a",
            started_at=NOW,
            finished_at=NOW,
            duration_ms=1200,
            status="SUCCESS",
            coverage="COMPLETE",
            hit_count=2,
            error_message=None,
        )
    )

    assert [source.slug for source in await service.list_sources()] == ["shop-a", "shop-b", "shop-c"]
    assert [attribute.code for attribute in await service.list_attributes()] == ["price", "rooms", "neighbourhood"]
    assert [scan.id for scan in await service.list_scans()] == [1]
    assert [scan.id for scan in await service.list_scans(subscription_id=2)] == [1]
    assert [scan.id for scan in await service.list_scans(subscription_id=3)] == []


async def test_reads_raise_not_found_for_unknown_ids() -> None:
    service, _, _, _ = _service()

    with pytest.raises(ResourceNotFoundError):
        await service.get_watch(999)
    with pytest.raises(ResourceNotFoundError):
        await service.get_subscription(999)
    with pytest.raises(ResourceNotFoundError):
        await service.get_revision(999)


@pytest.mark.parametrize(
    "definition",
    [
        _definition(name="   "),
        _definition(concern=""),
        _definition(sources=("unknown",)),
        _definition(sources=("shop-a", "shop-a")),
        _definition(criteria=(model.Criterion(attribute="missing", operator="lte", value=1),)),
        _definition(criteria=(model.Criterion(attribute="price", operator="eq", value="cheap"),)),  # type: ignore[arg-type]
        _definition(criteria=(model.Criterion(attribute="price", operator="bogus", value=10),)),  # type: ignore[arg-type]
        _definition(criteria=(model.Criterion(attribute="neighbourhood", operator="lte", value="Centro"),)),
        _definition(criteria=(model.Criterion(attribute="rooms", operator="eq", value=2.5),)),
        _definition(triggers=(model.Trigger(type="new", attribute="price"),)),
        _definition(triggers=(model.Trigger(type="new", value=10),)),
        _definition(triggers=(model.Trigger(type="below", attribute="price"),)),
        _definition(triggers=(model.Trigger(type="below", attribute="price", percent=decimal.Decimal("5"), value=10),)),
        _definition(triggers=(model.Trigger(type="below", attribute="neighbourhood", value="Centro"),)),
        _definition(triggers=(model.Trigger(type="drop", attribute="price"),)),
        _definition(
            triggers=(
                model.Trigger(
                    type="drop",
                    attribute="price",
                    percent=decimal.Decimal("5"),
                    value=decimal.Decimal("10"),
                ),
            )
        ),
        _definition(triggers=(model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("0")),)),
        _definition(triggers=(model.Trigger(type="drop", attribute="price", value=decimal.Decimal("-1")),)),
        _definition(triggers=(model.Trigger(type="drop", attribute="neighbourhood", percent=decimal.Decimal("5")),)),
        _definition(triggers=(model.Trigger(type="bogus"),)),  # type: ignore[arg-type]
    ],
)
async def test_invalid_definitions_are_rejected_without_writing(
    definition: model.WatchDefinition,
) -> None:
    service, watches, _, _ = _service()

    with pytest.raises(InvalidArgumentError):
        await service.create_watch(definition)
    assert watches.watches == {}
    assert watches.revisions == []


async def test_edit_validation_failure_leaves_the_watch_untouched() -> None:
    service, watches, _, _ = _service()
    created = await service.create_watch(_definition())

    with pytest.raises(InvalidArgumentError):
        await service.update_watch(created.id, _definition(triggers=(model.Trigger(type="below", attribute="price"),)))

    assert len(watches.revisions) == 1

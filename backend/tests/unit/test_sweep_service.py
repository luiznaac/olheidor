"""Sweep orchestration: one scan per due subscription, deadline, coverage and failure isolation."""

from __future__ import annotations

import datetime
import logging

import pytest

from olheidor.usecase.briefing import model as briefing_model
from olheidor.usecase.hits import model as hits_model
from olheidor.usecase.observation import adapter as source_adapter
from olheidor.usecase.observation import model as observation_model
from olheidor.usecase.observation import recorder as observation_recorder
from olheidor.usecase.sweep import model
from olheidor.usecase.sweep import service as sweep_service
from tests import fixtures

NOW = datetime.datetime(2026, 12, 28, 6, 0, 5, tzinfo=datetime.UTC)
NEXT_DAY = datetime.datetime(2026, 12, 29, 6, 0, tzinfo=datetime.UTC)
BIXO = observation_model.SourceDescriptor(slug="bixo", name="Bixo Café", platform="nuvemshop")
OTHER = observation_model.SourceDescriptor(slug="other", name="Other", platform="custom")


class FakeTransaction:
    async def execute(self, block):  # type: ignore[no-untyped-def]
        return await block()


class FakeStore:
    def __init__(self) -> None:
        self.observations: list[observation_model.ObservationRecord] = []

    async def ensure_source(self, source: observation_model.SourceDescriptor, observed_at: datetime.datetime) -> int:
        return 1

    async def ensure_attributes(self, attributes):  # type: ignore[no-untyped-def]
        return {attribute.code: index + 1 for index, attribute in enumerate(attributes)}

    async def replace_coverage(self, source_id: int, attribute_ids):  # type: ignore[no-untyped-def]
        return None

    async def record_observation(self, record: observation_model.ObservationRecord) -> None:
        self.observations.append(record)


class FakeRepository:
    def __init__(self, subscriptions: list[model.DueSubscription]) -> None:
        self.subscriptions = subscriptions
        self.closed_stale_calls: list[datetime.datetime] = []
        self.begin_calls: list[tuple[int, datetime.datetime]] = []
        self.finish_calls: list[dict[str, object]] = []
        self._next_scan_id = 100

    async def close_stale_running_scans(self, now: datetime.datetime) -> int:
        self.closed_stale_calls.append(now)
        return 0

    async def list_due_subscriptions(self, now: datetime.datetime) -> list[model.DueSubscription]:
        return list(self.subscriptions)

    async def begin_scan(self, subscription_id: int, *, now: datetime.datetime) -> int:
        self.begin_calls.append((subscription_id, now))
        self._next_scan_id += 1
        return self._next_scan_id

    async def finish_scan(self, scan_id: int, subscription_id: int, **kwargs: object) -> None:
        self.finish_calls.append({"scan_id": scan_id, "subscription_id": subscription_id, **kwargs})


class FakeEvaluator:
    def __init__(self, hits: tuple[hits_model.Hit, ...] = ()) -> None:
        self.hits = hits
        self.calls: list[int] = []

    async def execute(self, scan_id: int) -> hits_model.ScanEvaluation:
        self.calls.append(scan_id)
        return hits_model.ScanEvaluation(
            scan_id=scan_id,
            subscription_id=0,
            source_slug="bixo",
            hits=self.hits,
            suspects=(),
            remainder=(),
            unmatched_criteria=0,
        )


class FakeBriefingDelivery:
    def __init__(self) -> None:
        self.reports: list[briefing_model.WatchScanReport] = []

    async def deliver(self, report: briefing_model.WatchScanReport) -> None:
        self.reports.append(report)


def _service(
    repository: FakeRepository,
    resolver: fixtures.StubSourceAdapterResolver,
    store: FakeStore,
    *,
    deadline: float = model.SCAN_DEADLINE_SECONDS,
    evaluator: FakeEvaluator | None = None,
    briefing_delivery: FakeBriefingDelivery | None = None,
) -> sweep_service.SweepService:
    clock = fixtures.MutableClock(NOW)
    recorder = observation_recorder.RecordSourceSnapshot(store, FakeTransaction(), clock)
    return sweep_service.SweepService(
        repository=repository,
        adapters=resolver,
        recorder=recorder,
        hit_evaluator=evaluator or FakeEvaluator(),
        briefing_delivery=briefing_delivery or FakeBriefingDelivery(),
        transactions=FakeTransaction(),
        clock=clock,
        deadline_seconds=deadline,
    )


async def test_scans_every_due_subscription_exactly_once() -> None:
    subscriptions = [
        model.DueSubscription(id=1, watch_id=10, watch_name="Coffee", source=BIXO),
        model.DueSubscription(id=2, watch_id=11, watch_name="Other", source=OTHER),
    ]
    repository = FakeRepository(subscriptions)
    bixo_adapter = fixtures.StubSourceAdapter(BIXO, entities=2, declared_total=2)
    other_adapter = fixtures.StubSourceAdapter(OTHER, entities=2, declared_total=2)
    resolver = fixtures.StubSourceAdapterResolver({"bixo": bixo_adapter, "other": other_adapter})
    store = FakeStore()
    service = _service(repository, resolver, store)

    summary = await service.run()

    assert summary == model.SweepSummary(scanned=2, succeeded=2, failed=0)
    assert repository.closed_stale_calls == [NOW]
    assert [subscription_id for subscription_id, _ in repository.begin_calls] == [1, 2]
    assert bixo_adapter.read_calls == 1
    assert other_adapter.read_calls == 1
    assert len(store.observations) == 4
    assert len(repository.finish_calls) == 2
    for call in repository.finish_calls:
        assert call["finished_at"] == NOW
        assert call["next_scan_at"] == NEXT_DAY
        assert call["status"] is model.ScanStatus.SUCCESS
        assert call["coverage"] is model.Coverage.COMPLETE
        assert call["hit_count"] == 0
        assert call["error_message"] is None


async def test_a_successful_scan_records_the_evaluation_hit_count() -> None:
    repository = FakeRepository([model.DueSubscription(id=1, watch_id=10, watch_name="Coffee", source=BIXO)])
    resolver = fixtures.StubSourceAdapterResolver(
        {"bixo": fixtures.StubSourceAdapter(BIXO, entities=2, declared_total=2)}
    )
    hit = hits_model.Hit(
        entity_id=1,
        source_entity_id="entity-0",
        url="https://bixo.example/0",
        title="Item 0",
        observation_id=1,
        triggers=(),
        values={},
    )
    evaluator = FakeEvaluator(hits=(hit, hit))
    service = _service(repository, resolver, FakeStore(), evaluator=evaluator)

    await service.run()

    assert len(evaluator.calls) == 1
    assert repository.finish_calls[0]["hit_count"] == 2


async def test_a_failed_scan_never_evaluates_hits() -> None:
    repository = FakeRepository([model.DueSubscription(id=1, watch_id=10, watch_name="Coffee", source=BIXO)])
    resolver = fixtures.StubSourceAdapterResolver(
        {"bixo": fixtures.StubSourceAdapter(BIXO, error=source_adapter.SourceReadError("store unreachable"))}
    )
    evaluator = FakeEvaluator()
    service = _service(repository, resolver, FakeStore(), evaluator=evaluator)

    await service.run()

    assert evaluator.calls == []


async def test_a_read_short_of_the_declared_total_records_partial_coverage() -> None:
    repository = FakeRepository([model.DueSubscription(id=1, watch_id=10, watch_name="Coffee", source=BIXO)])
    resolver = fixtures.StubSourceAdapterResolver(
        {"bixo": fixtures.StubSourceAdapter(BIXO, entities=2, declared_total=3)}
    )
    service = _service(repository, resolver, FakeStore())

    summary = await service.run()

    assert summary == model.SweepSummary(scanned=1, succeeded=1, failed=0)
    assert repository.finish_calls[0]["status"] is model.ScanStatus.SUCCESS
    assert repository.finish_calls[0]["coverage"] is model.Coverage.PARTIAL


async def test_a_scan_past_the_deadline_ends_failure_with_partial_coverage() -> None:
    repository = FakeRepository([model.DueSubscription(id=1, watch_id=10, watch_name="Coffee", source=BIXO)])
    resolver = fixtures.StubSourceAdapterResolver({"bixo": fixtures.StubSourceAdapter(BIXO, delay=0.2)})
    service = _service(repository, resolver, FakeStore(), deadline=0.01)

    summary = await service.run()

    assert summary == model.SweepSummary(scanned=1, succeeded=0, failed=1)
    call = repository.finish_calls[0]
    assert call["status"] is model.ScanStatus.FAILURE
    assert call["coverage"] is model.Coverage.PARTIAL
    assert call["error_message"] == model.SCAN_DEADLINE_ERROR
    assert call["next_scan_at"] == NEXT_DAY


async def test_a_failing_source_does_not_stop_the_other_due_subscriptions() -> None:
    subscriptions = [
        model.DueSubscription(id=1, watch_id=10, watch_name="Coffee", source=BIXO),
        model.DueSubscription(id=2, watch_id=11, watch_name="Other", source=OTHER),
    ]
    repository = FakeRepository(subscriptions)
    resolver = fixtures.StubSourceAdapterResolver(
        {
            "bixo": fixtures.StubSourceAdapter(BIXO, error=source_adapter.SourceReadError("store unreachable")),
            "other": fixtures.StubSourceAdapter(OTHER, entities=1, declared_total=1),
        }
    )
    service = _service(repository, resolver, FakeStore())

    summary = await service.run()

    assert summary == model.SweepSummary(scanned=2, succeeded=1, failed=1)
    by_subscription = {call["subscription_id"]: call for call in repository.finish_calls}
    assert by_subscription[1]["status"] is model.ScanStatus.FAILURE
    assert by_subscription[1]["coverage"] is model.Coverage.PARTIAL
    assert by_subscription[1]["error_message"] == "store unreachable"
    assert by_subscription[2]["status"] is model.ScanStatus.SUCCESS


async def test_no_due_subscriptions_is_a_noop() -> None:
    repository = FakeRepository([])
    resolver = fixtures.StubSourceAdapterResolver({})
    service = _service(repository, resolver, FakeStore())

    summary = await service.run()

    assert summary == model.SweepSummary(scanned=0, succeeded=0, failed=0)
    assert repository.begin_calls == []


async def test_delivers_one_briefing_report_per_watch_with_all_its_sources_in_order() -> None:
    subscriptions = [
        model.DueSubscription(id=1, watch_id=10, watch_name="Coffee", source=BIXO),
        model.DueSubscription(id=2, watch_id=10, watch_name="Coffee", source=OTHER),
        model.DueSubscription(id=3, watch_id=11, watch_name="Other", source=BIXO),
    ]
    repository = FakeRepository(subscriptions)
    resolver = fixtures.StubSourceAdapterResolver(
        {
            "bixo": fixtures.StubSourceAdapter(BIXO, entities=1, declared_total=1),
            "other": fixtures.StubSourceAdapter(OTHER, entities=1, declared_total=1),
        }
    )
    briefing_delivery = FakeBriefingDelivery()
    service = _service(repository, resolver, FakeStore(), briefing_delivery=briefing_delivery)

    await service.run()

    assert [report.watch_id for report in briefing_delivery.reports] == [10, 11]
    first = briefing_delivery.reports[0]
    assert first.watch_name == "Coffee"
    assert first.scan_time == NOW
    assert [source.source_slug for source in first.sources] == ["bixo", "other"]
    assert all(source.status is model.ScanStatus.SUCCESS for source in first.sources)
    assert all(source.evaluation is not None for source in first.sources)
    assert [source.source_slug for source in briefing_delivery.reports[1].sources] == ["bixo"]


async def test_background_sweep_logs_carry_a_job_id(caplog: pytest.LogCaptureFixture) -> None:
    repository = FakeRepository([model.DueSubscription(id=1, watch_id=10, watch_name="Coffee", source=BIXO)])
    resolver = fixtures.StubSourceAdapterResolver(
        {"bixo": fixtures.StubSourceAdapter(BIXO, error=source_adapter.SourceReadError("store unreachable"))}
    )
    service = _service(repository, resolver, FakeStore())

    with caplog.at_level(logging.ERROR):
        await service.run()

    records = [record for record in caplog.records if record.getMessage() == "scan.failed"]
    assert records
    assert records[0].__dict__.get("job.id")


async def test_a_failed_scan_is_reported_to_briefing_without_an_evaluation() -> None:
    repository = FakeRepository([model.DueSubscription(id=1, watch_id=10, watch_name="Coffee", source=BIXO)])
    resolver = fixtures.StubSourceAdapterResolver(
        {"bixo": fixtures.StubSourceAdapter(BIXO, error=source_adapter.SourceReadError("store unreachable"))}
    )
    briefing_delivery = FakeBriefingDelivery()
    service = _service(repository, resolver, FakeStore(), briefing_delivery=briefing_delivery)

    await service.run()

    assert len(briefing_delivery.reports) == 1
    source = briefing_delivery.reports[0].sources[0]
    assert source.status is model.ScanStatus.FAILURE
    assert source.error_message == "store unreachable"
    assert source.evaluation is None

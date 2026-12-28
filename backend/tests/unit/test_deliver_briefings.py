"""DeliverBriefings: posts composed briefings, skips zero hits and records one error row on failure."""

from __future__ import annotations

import datetime
import logging

import pytest

from olheidor.usecase.briefing import gateway as briefing_gateway
from olheidor.usecase.briefing import model as briefing_model
from olheidor.usecase.briefing import service as briefing_service
from olheidor.usecase.hits import model as hits_model
from olheidor.usecase.sweep import model as sweep_model
from olheidor.usecase.watch import model as watch_model
from tests import fixtures

AT = datetime.datetime(2026, 12, 28, 6, 0, 5, tzinfo=datetime.UTC)


class FakeTransaction:
    async def execute(self, block):  # type: ignore[no-untyped-def]
        return await block()


class FakeGateway:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.sent: list[tuple[briefing_model.Briefing, datetime.datetime]] = []

    async def send(self, briefing: briefing_model.Briefing, *, sent_at: datetime.datetime) -> None:
        self.sent.append((briefing, sent_at))
        if self.error is not None:
            raise self.error


class FakeErrorRepository:
    def __init__(self) -> None:
        self.rows: list[dict[str, object]] = []

    async def record_error(
        self,
        *,
        watch_id: int,
        request_id: str,
        error_message: str,
        created_at: datetime.datetime,
    ) -> None:
        self.rows.append(
            {
                "watch_id": watch_id,
                "request_id": request_id,
                "error_message": error_message,
                "created_at": created_at,
            }
        )


def _report(*, hits: bool = True) -> briefing_model.WatchScanReport:
    hit = hits_model.Hit(
        entity_id=1,
        source_entity_id="entity-1",
        url="https://shop.example/1",
        title="Bixo 1 kg",
        observation_id=1,
        triggers=(watch_model.Trigger(type="new"),),
        values={"price": fixtures.money_value("155.72")},
    )
    evaluation = hits_model.ScanEvaluation(
        scan_id=1,
        subscription_id=1,
        source_slug="shop-a",
        hits=(hit,) if hits else (),
        suspects=(),
        remainder=(),
        unmatched_criteria=0,
    )
    return briefing_model.WatchScanReport(
        watch_id=7,
        watch_name="Coffee",
        scan_time=AT,
        sources=(
            briefing_model.SourceScanReport(
                source_slug="shop-a",
                source_name="Shop A",
                status=sweep_model.ScanStatus.SUCCESS,
                error_message=None,
                evaluation=evaluation,
            ),
        ),
    )


def _service(
    gateway: FakeGateway,
    *,
    errors: FakeErrorRepository | None = None,
    clock: fixtures.MutableClock | None = None,
) -> tuple[briefing_service.DeliverBriefings, FakeErrorRepository, fixtures.MutableClock]:
    error_repository = errors or FakeErrorRepository()
    the_clock = clock or fixtures.MutableClock(AT)
    service = briefing_service.DeliverBriefings(
        gateway=gateway,
        errors=error_repository,
        transactions=FakeTransaction(),
        clock=the_clock,
    )
    return service, error_repository, the_clock


async def test_posts_one_briefing_when_hits_fired() -> None:
    gateway = FakeGateway()
    service, errors, clock = _service(gateway)

    await service.deliver(_report())

    assert len(gateway.sent) == 1
    briefing, sent_at = gateway.sent[0]
    assert briefing.watch_name == "Coffee"
    assert briefing.request_id == briefing_model.briefing_request_id(7, AT)
    assert sent_at == clock.instant
    assert errors.rows == []


async def test_posts_nothing_when_there_are_zero_hits() -> None:
    gateway = FakeGateway()
    service, errors, _ = _service(gateway)

    await service.deliver(_report(hits=False))

    assert gateway.sent == []
    assert errors.rows == []


async def test_a_failed_post_records_exactly_one_error_row_and_does_not_retry(
    caplog: pytest.LogCaptureFixture,
) -> None:
    gateway = FakeGateway(error=briefing_gateway.BriefingDeliveryError("hermes briefing rejected with status 502"))
    service, errors, clock = _service(gateway)

    with caplog.at_level(logging.ERROR):
        await service.deliver(_report())

    assert len(gateway.sent) == 1
    assert len(errors.rows) == 1
    row = errors.rows[0]
    assert row["watch_id"] == 7
    assert row["request_id"] == briefing_model.briefing_request_id(7, AT)
    assert row["error_message"] == "hermes briefing rejected with status 502"
    assert row["created_at"] == clock.instant
    assert any(
        record.getMessage() == "briefing.failed" and record.__dict__.get("watch.id") == 7 for record in caplog.records
    )

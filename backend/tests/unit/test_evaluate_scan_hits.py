"""EvaluateScanHits service: load, evaluate, mark suspects, report and return the evaluation."""

from __future__ import annotations

import decimal
import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import TypeVar

import pytest

from olheidor.usecase.hits import model as hits_model
from olheidor.usecase.hits import service as hits_service
from olheidor.usecase.watch import model as watch_model
from tests import fixtures

_T = TypeVar("_T")


class FakeTransaction:
    def __init__(self) -> None:
        self.calls = 0

    async def execute(self, block: Callable[[], Awaitable[_T]]) -> _T:
        self.calls += 1
        return await block()


class FakeHitRepository:
    def __init__(self, subject: hits_model.ScanSubject) -> None:
        self.subject = subject
        self.loaded: list[int] = []
        self.marked: list[tuple[int, ...]] = []

    async def load_scan_subject(self, scan_id: int) -> hits_model.ScanSubject:
        self.loaded.append(scan_id)
        return self.subject

    async def mark_suspects(self, observation_ids: Sequence[int]) -> None:
        self.marked.append(tuple(observation_ids))


def _subject() -> hits_model.ScanSubject:
    previous = fixtures.observation_snapshot(1, {"price": fixtures.money_value("100.00")})
    suspect = fixtures.observation_snapshot(2, {"price": fixtures.money_value("161.00")})
    fresh = fixtures.observation_snapshot(3, {"price": fixtures.money_value("70.00")})
    return hits_model.ScanSubject(
        scan_id=42,
        subscription_id=7,
        watch_id=3,
        source_slug="shop-a",
        criteria=(),
        triggers=(
            watch_model.Trigger(type="new"),
            watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("10")),
        ),
        covered_attributes=frozenset({"price"}),
        entities=(
            hits_model.EntityHistory(
                entity_id=1,
                source_entity_id="entity-1",
                url="https://shop.example/1",
                title="Item 1",
                current=suspect,
                previous=previous,
                baseline=previous,
            ),
            hits_model.EntityHistory(
                entity_id=2,
                source_entity_id="entity-2",
                url="https://shop.example/2",
                title="Item 2",
                current=fresh,
                previous=None,
                baseline=None,
            ),
        ),
    )


async def test_loads_evaluates_marks_suspects_reports_and_returns_the_evaluation(
    caplog: pytest.LogCaptureFixture,
) -> None:
    repository = FakeHitRepository(_subject())
    transactions = FakeTransaction()
    service = hits_service.EvaluateScanHits(
        repository=repository,
        transactions=transactions,
    )

    with caplog.at_level(logging.WARNING):
        evaluation = await service.execute(42)

    assert repository.loaded == [42]
    assert transactions.calls == 1
    assert repository.marked == [(2,)]
    assert [hit.entity_id for hit in evaluation.hits] == [2]
    assert [suspect.observation_id for suspect in evaluation.suspects] == [2]
    assert any(
        record.getMessage() == "observation.suspect" and record.__dict__.get("observation.id") == 2
        for record in caplog.records
    )


async def test_does_not_write_when_there_are_no_suspects() -> None:
    subject = hits_model.ScanSubject(
        scan_id=42,
        subscription_id=7,
        watch_id=3,
        source_slug="shop-a",
        criteria=(),
        triggers=(watch_model.Trigger(type="new"),),
        covered_attributes=frozenset({"price"}),
        entities=(
            hits_model.EntityHistory(
                entity_id=1,
                source_entity_id="entity-1",
                url="https://shop.example/1",
                title="Item 1",
                current=fixtures.observation_snapshot(1, {"price": fixtures.money_value("70.00")}),
                previous=None,
                baseline=None,
            ),
        ),
    )
    repository = FakeHitRepository(subject)
    service = hits_service.EvaluateScanHits(
        repository=repository,
        transactions=FakeTransaction(),
    )

    evaluation = await service.execute(42)

    assert repository.marked == []
    assert len(evaluation.hits) == 1

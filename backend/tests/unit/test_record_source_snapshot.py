from __future__ import annotations

import datetime
import decimal
from collections.abc import Awaitable, Callable, Sequence
from typing import TypeVar

import pytest

from olheidor.usecase.commons import exceptions
from olheidor.usecase.commons import time as clock_port
from olheidor.usecase.observation import adapter as source_adapter
from olheidor.usecase.observation import model
from olheidor.usecase.observation import recorder as observation_recorder
from olheidor.usecase.observation import store as observation_store
from tests import fixtures

_T = TypeVar("_T")


class FakeTransaction:
    def __init__(self) -> None:
        self.calls = 0

    async def execute(self, block: Callable[[], Awaitable[_T]]) -> _T:
        self.calls += 1
        return await block()


class FakeStore:
    def __init__(self) -> None:
        self.sources: list[tuple[model.SourceDescriptor, datetime.datetime]] = []
        self.attributes: list[tuple[model.AttributeDefinition, ...]] = []
        self.coverage: list[tuple[int, Sequence[int]]] = []
        self.observations: list[model.ObservationRecord] = []

    async def ensure_source(self, source: model.SourceDescriptor, observed_at: datetime.datetime) -> int:
        self.sources.append((source, observed_at))
        return 7

    async def ensure_attributes(self, attributes: Sequence[model.AttributeDefinition]) -> dict[str, int]:
        tuple_attributes = tuple(attributes)
        self.attributes.append(tuple_attributes)
        return {attribute.code: index + 1 for index, attribute in enumerate(tuple_attributes)}

    async def replace_coverage(self, source_id: int, attribute_ids: Sequence[int]) -> None:
        self.coverage.append((source_id, tuple(attribute_ids)))

    async def record_observation(self, record: model.ObservationRecord) -> None:
        self.observations.append(record)


class FakeAdapter:
    def __init__(self, snapshot: model.SourceSnapshot) -> None:
        self._snapshot = snapshot
        self.read_calls = 0

    @property
    def descriptor(self) -> model.SourceDescriptor:
        return fixtures.BIXO_SOURCE

    @property
    def attributes(self) -> tuple[model.AttributeDefinition, ...]:
        return (
            model.AttributeDefinition(code="price", label="Price", value_type=model.ValueType.MONEY, unit="BRL"),
            model.AttributeDefinition(code="category", label="Category", value_type=model.ValueType.ENUM),
        )

    @property
    def read_path(self) -> str:
        return "/stub"

    async def read(self, criteria: object = ()) -> model.SourceSnapshot:
        del criteria
        self.read_calls += 1
        return self._snapshot


def _entity() -> model.EntityObservation:
    return model.EntityObservation(
        source_entity_id="1522969460",
        url="https://bixo.example/produtos/cafe",
        title="Café — 250g / GRÃO",
        values=(
            model.AttributeValue("price", model.TypedValue(money=decimal.Decimal("39.90"))),
            model.AttributeValue("category", model.TypedValue(enum="CAFÉS FIXOS")),
        ),
    )


async def test_records_the_source_coverage_and_each_entity_in_one_transaction() -> None:
    store = FakeStore()
    transaction = FakeTransaction()
    instant = datetime.datetime(2026, 12, 27, 9, 0, tzinfo=datetime.UTC)
    adapter = FakeAdapter(model.SourceSnapshot(entities=(_entity(),)))
    service = observation_recorder.RecordSourceSnapshot(store, transaction, clock_port.FixedClock(instant))

    await service.execute(scan_id=42, adapter=adapter)

    assert adapter.read_calls == 1
    assert transaction.calls == 1
    assert store.sources == [(adapter.descriptor, instant)]
    assert store.attributes == [adapter.attributes]
    assert store.coverage == [(7, (1, 2))]
    assert store.observations == [
        model.ObservationRecord(
            scan_id=42,
            source_id=7,
            entity=_entity(),
            attribute_ids={"price": 1, "category": 2},
            observed_at=instant,
        )
    ]


async def test_rejects_a_value_for_an_attribute_the_adapter_does_not_declare() -> None:
    store = FakeStore()
    transaction = FakeTransaction()
    undeclared_entity = model.EntityObservation(
        source_entity_id="1",
        url="https://bixo.example/produtos/cafe",
        title="Café",
        values=(model.AttributeValue("list_price", model.TypedValue(money=decimal.Decimal("59.90"))),),
    )
    adapter = FakeAdapter(model.SourceSnapshot(entities=(undeclared_entity,)))
    service = observation_recorder.RecordSourceSnapshot(
        store,
        transaction,
        clock_port.FixedClock(datetime.datetime(2026, 12, 27, tzinfo=datetime.UTC)),
    )

    with pytest.raises(exceptions.InvalidArgumentError, match="list_price"):
        await service.execute(scan_id=1, adapter=adapter)

    assert transaction.calls == 0
    assert store.sources == []


def test_typed_value_carries_exactly_one_column() -> None:
    with pytest.raises(exceptions.InvalidArgumentError):
        model.TypedValue()
    with pytest.raises(exceptions.InvalidArgumentError):
        model.TypedValue(money=decimal.Decimal("1.00"), enum="CAFÉS")


def test_source_read_error_is_a_domain_error() -> None:
    assert issubclass(source_adapter.SourceReadError, exceptions.DomainError)


def test_adapter_and_store_declare_structural_ports() -> None:
    adapter: source_adapter.ISourceAdapter = FakeAdapter(model.SourceSnapshot(entities=()))
    store: observation_store.IObservationStore = FakeStore()
    assert adapter.descriptor.slug == "bixo"
    assert store is not None


async def test_records_each_unique_entity_once_and_reports_the_read_counts() -> None:
    store = FakeStore()
    transaction = FakeTransaction()
    instant = datetime.datetime(2026, 12, 27, 9, 0, tzinfo=datetime.UTC)
    duplicate = _entity()
    adapter = FakeAdapter(model.SourceSnapshot(entities=(duplicate, duplicate), declared_total=1))
    service = observation_recorder.RecordSourceSnapshot(store, transaction, clock_port.FixedClock(instant))

    result = await service.execute(scan_id=42, adapter=adapter)

    assert result == observation_recorder.RecordedSnapshot(unique_entity_ids=1, declared_total=1)
    assert len(store.observations) == 1

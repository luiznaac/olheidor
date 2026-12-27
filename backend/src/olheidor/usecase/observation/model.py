"""Domain models for the observation store (ADR 0001, ADR 0002)."""

from __future__ import annotations

import dataclasses
import datetime
import decimal
import enum
from collections.abc import Mapping

from olheidor.usecase.commons import exceptions


class ValueType(enum.StrEnum):
    MONEY = "money"
    AREA = "area"
    INTEGER = "integer"
    TEXT = "text"
    ENUM = "enum"


@dataclasses.dataclass(frozen=True, slots=True)
class AttributeDefinition:
    code: str
    label: str
    value_type: ValueType
    unit: str | None = None


@dataclasses.dataclass(frozen=True, slots=True)
class TypedValue:
    money: decimal.Decimal | None = None
    area: decimal.Decimal | None = None
    integer: int | None = None
    text: str | None = None
    enum: str | None = None

    def __post_init__(self) -> None:
        columns = (self.money, self.area, self.integer, self.text, self.enum)
        if sum(value is not None for value in columns) != 1:
            raise exceptions.InvalidArgumentError("a typed value carries exactly one column")


@dataclasses.dataclass(frozen=True, slots=True)
class AttributeValue:
    attribute_code: str
    value: TypedValue


@dataclasses.dataclass(frozen=True, slots=True)
class EntityObservation:
    source_entity_id: str
    url: str
    title: str
    values: tuple[AttributeValue, ...]


@dataclasses.dataclass(frozen=True, slots=True)
class SourceSnapshot:
    entities: tuple[EntityObservation, ...]
    declared_total: int | None = None


@dataclasses.dataclass(frozen=True, slots=True)
class ObservationRecord:
    scan_id: int
    source_id: int
    entity: EntityObservation
    attribute_ids: Mapping[str, int]
    observed_at: datetime.datetime


@dataclasses.dataclass(frozen=True, slots=True)
class SourceDescriptor:
    slug: str
    name: str
    platform: str

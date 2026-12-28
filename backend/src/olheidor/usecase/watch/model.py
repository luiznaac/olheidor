"""Watch domain models, typed values and the daily scan clock (ADR 0005)."""

from __future__ import annotations

import datetime
import decimal
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

type ValueType = Literal["money", "area", "integer", "text", "enum"]
type Operator = Literal["eq", "ne", "lt", "lte", "gt", "gte"]
type TriggerType = Literal["new", "drop", "below"]
type SubscriptionState = Literal["active", "paused", "retired"]
type ScalarValue = decimal.Decimal | int | str

VALUE_TYPES: frozenset[str] = frozenset({"money", "area", "integer", "text", "enum"})
OPERATORS: frozenset[str] = frozenset({"eq", "ne", "lt", "lte", "gt", "gte"})
ORDERED_OPERATORS: frozenset[str] = frozenset({"lt", "lte", "gt", "gte"})
TRIGGER_TYPES: frozenset[str] = frozenset({"new", "drop", "below"})
NUMERIC_VALUE_TYPES: frozenset[str] = frozenset({"money", "area", "integer"})

SCAN_HOUR_UTC = 6


def next_daily_scan(now: datetime.datetime) -> datetime.datetime:
    """Return the next 06:00 UTC instant at or after ``now`` (strictly after)."""
    utc = now.astimezone(datetime.UTC)
    candidate = utc.replace(hour=SCAN_HOUR_UTC, minute=0, second=0, microsecond=0)
    if candidate <= utc:
        candidate += datetime.timedelta(days=1)
    return candidate


@dataclass(frozen=True, slots=True)
class Source:
    id: int
    slug: str
    name: str
    platform: str


@dataclass(frozen=True, slots=True)
class Attribute:
    id: int
    code: str
    label: str
    value_type: ValueType
    unit: str | None


@dataclass(frozen=True, slots=True)
class Criterion:
    attribute: str
    operator: Operator
    value: ScalarValue


type Criteria = Sequence[Criterion]


@dataclass(frozen=True, slots=True)
class Trigger:
    type: TriggerType
    attribute: str | None = None
    percent: decimal.Decimal | None = None
    value: ScalarValue | None = None


@dataclass(frozen=True, slots=True)
class WatchDefinition:
    name: str
    concern: str
    criteria: tuple[Criterion, ...]
    triggers: tuple[Trigger, ...]
    sources: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class WatchRevision:
    id: int
    watch_id: int
    revision: int
    name: str
    concern: str
    criteria: tuple[Criterion, ...]
    triggers: tuple[Trigger, ...]
    created_at: datetime.datetime


@dataclass(frozen=True, slots=True)
class Subscription:
    id: int
    watch_id: int
    watch_name: str
    watch_paused: bool
    source_id: int
    source_slug: str
    source_name: str
    next_scan_at: datetime.datetime
    retired_at: datetime.datetime | None
    created_at: datetime.datetime

    @property
    def state(self) -> SubscriptionState:
        if self.retired_at is not None:
            return "retired"
        if self.watch_paused:
            return "paused"
        return "active"


@dataclass(frozen=True, slots=True)
class Watch:
    id: int
    paused: bool
    created_at: datetime.datetime
    updated_at: datetime.datetime
    revision: WatchRevision
    subscriptions: tuple[Subscription, ...]


@dataclass(frozen=True, slots=True)
class Scan:
    id: int
    subscription_id: int
    watch_id: int
    watch_name: str
    source_slug: str
    started_at: datetime.datetime
    finished_at: datetime.datetime | None
    duration_ms: int | None
    status: str
    coverage: str | None
    hit_count: int
    error_message: str | None

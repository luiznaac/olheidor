"""Transport DTOs. Pydantic lives here, at the edge — never in `usecase`."""

from __future__ import annotations

import decimal
from datetime import datetime
from typing import Self, cast

from pydantic import BaseModel, Field

from olheidor.usecase.health.checker import HealthCheckResult
from olheidor.usecase.sweep import model as sweep_model
from olheidor.usecase.watch import model


class HealthCheckResponse(BaseModel):
    service_name: str
    is_healthy: bool
    timestamp: datetime

    @classmethod
    def from_domain(cls, result: HealthCheckResult) -> Self:
        return cls(
            service_name=result.service_name,
            is_healthy=result.is_healthy,
            timestamp=result.timestamp,
        )


def _scalar_to_dto(value: model.ScalarValue) -> int | float | str:
    if isinstance(value, decimal.Decimal):
        return float(value)
    return value


class SourceResponse(BaseModel):
    id: int
    slug: str
    name: str
    platform: str

    @classmethod
    def from_domain(cls, source: model.Source) -> Self:
        return cls(id=source.id, slug=source.slug, name=source.name, platform=source.platform)


class AttributeResponse(BaseModel):
    id: int
    code: str
    label: str
    value_type: str
    unit: str | None

    @classmethod
    def from_domain(cls, attribute: model.Attribute) -> Self:
        return cls(
            id=attribute.id,
            code=attribute.code,
            label=attribute.label,
            value_type=attribute.value_type,
            unit=attribute.unit,
        )


class CriterionInput(BaseModel):
    attribute: str
    operator: str
    value: int | float | str

    def to_domain(self) -> model.Criterion:
        return model.Criterion(
            attribute=self.attribute,
            operator=cast(model.Operator, self.operator),
            value=cast(model.ScalarValue, self.value),
        )


class TriggerInput(BaseModel):
    type: str
    attribute: str | None = None
    percent: float | None = None
    value: int | float | str | None = None

    def to_domain(self) -> model.Trigger:
        percent = None if self.percent is None else decimal.Decimal(str(self.percent))
        return model.Trigger(
            type=cast(model.TriggerType, self.type),
            attribute=self.attribute,
            percent=percent,
            value=cast(model.ScalarValue | None, self.value),
        )


class WatchRequest(BaseModel):
    name: str
    concern: str
    criteria: list[CriterionInput] = Field(default_factory=list)
    triggers: list[TriggerInput] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)

    def to_domain(self) -> model.WatchDefinition:
        return model.WatchDefinition(
            name=self.name,
            concern=self.concern,
            criteria=tuple(criterion.to_domain() for criterion in self.criteria),
            triggers=tuple(trigger.to_domain() for trigger in self.triggers),
            sources=tuple(self.sources),
        )


class CriterionResponse(BaseModel):
    attribute: str
    operator: str
    value: int | float | str

    @classmethod
    def from_domain(cls, criterion: model.Criterion) -> Self:
        return cls(
            attribute=criterion.attribute,
            operator=criterion.operator,
            value=_scalar_to_dto(criterion.value),
        )


class TriggerResponse(BaseModel):
    type: str
    attribute: str | None
    percent: float | None
    value: int | float | str | None

    @classmethod
    def from_domain(cls, trigger: model.Trigger) -> Self:
        return cls(
            type=trigger.type,
            attribute=trigger.attribute,
            percent=None if trigger.percent is None else float(trigger.percent),
            value=None if trigger.value is None else _scalar_to_dto(trigger.value),
        )


class WatchRevisionResponse(BaseModel):
    id: int
    watch_id: int
    revision: int
    name: str
    concern: str
    criteria: list[CriterionResponse]
    triggers: list[TriggerResponse]
    created_at: datetime

    @classmethod
    def from_domain(cls, revision: model.WatchRevision) -> Self:
        return cls(
            id=revision.id,
            watch_id=revision.watch_id,
            revision=revision.revision,
            name=revision.name,
            concern=revision.concern,
            criteria=[CriterionResponse.from_domain(criterion) for criterion in revision.criteria],
            triggers=[TriggerResponse.from_domain(trigger) for trigger in revision.triggers],
            created_at=revision.created_at,
        )


class SubscriptionResponse(BaseModel):
    id: int
    watch_id: int
    watch_name: str
    watch_paused: bool
    source_id: int
    source_slug: str
    source_name: str
    state: str
    next_scan_at: datetime
    retired_at: datetime | None
    created_at: datetime

    @classmethod
    def from_domain(cls, subscription: model.Subscription) -> Self:
        return cls(
            id=subscription.id,
            watch_id=subscription.watch_id,
            watch_name=subscription.watch_name,
            watch_paused=subscription.watch_paused,
            source_id=subscription.source_id,
            source_slug=subscription.source_slug,
            source_name=subscription.source_name,
            state=subscription.state,
            next_scan_at=subscription.next_scan_at,
            retired_at=subscription.retired_at,
            created_at=subscription.created_at,
        )


class WatchResponse(BaseModel):
    id: int
    paused: bool
    created_at: datetime
    updated_at: datetime
    revision: WatchRevisionResponse
    subscriptions: list[SubscriptionResponse]

    @classmethod
    def from_domain(cls, watch: model.Watch) -> Self:
        return cls(
            id=watch.id,
            paused=watch.paused,
            created_at=watch.created_at,
            updated_at=watch.updated_at,
            revision=WatchRevisionResponse.from_domain(watch.revision),
            subscriptions=[SubscriptionResponse.from_domain(sub) for sub in watch.subscriptions],
        )


class ScanResponse(BaseModel):
    id: int
    subscription_id: int
    watch_id: int
    watch_name: str
    source_slug: str
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    status: str
    coverage: str | None
    hit_count: int
    error_message: str | None

    @classmethod
    def from_domain(cls, scan: model.Scan) -> Self:
        return cls(
            id=scan.id,
            subscription_id=scan.subscription_id,
            watch_id=scan.watch_id,
            watch_name=scan.watch_name,
            source_slug=scan.source_slug,
            started_at=scan.started_at,
            finished_at=scan.finished_at,
            duration_ms=scan.duration_ms,
            status=scan.status,
            coverage=scan.coverage,
            hit_count=scan.hit_count,
            error_message=scan.error_message,
        )


class SweepResponse(BaseModel):
    scanned: int
    succeeded: int
    failed: int

    @classmethod
    def from_domain(cls, summary: sweep_model.SweepSummary) -> Self:
        return cls(scanned=summary.scanned, succeeded=summary.succeeded, failed=summary.failed)

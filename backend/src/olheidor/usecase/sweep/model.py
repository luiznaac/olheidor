"""Sweep domain rules: the 06:00 tick, the scan deadline and coverage (ADR 0003, ADR 0005)."""

from __future__ import annotations

import dataclasses
import enum

from olheidor.usecase.observation import model as observation_model
from olheidor.usecase.watch import model as watch_model

SCAN_DEADLINE_SECONDS = 180
SWEEP_CRON = "0 6 * * *"
SWEEP_ENDPOINT = "/sweep"
SWEEP_SYSTEM_NAME = "olheidor"
PERIODIC_TASK_TYPE = "periodic"
STALE_SCAN_ERROR = "stale RUNNING scan closed by sweep"
SCAN_DEADLINE_ERROR = "scan exceeded the 180 s deadline"


class ScanStatus(enum.StrEnum):
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"


class Coverage(enum.StrEnum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"


def coverage_for(unique_entity_ids: int, declared_total: int | None) -> Coverage:
    """Return COMPLETE only when the unique ids read equal the source's declared total."""
    if declared_total is not None and unique_entity_ids == declared_total:
        return Coverage.COMPLETE
    return Coverage.PARTIAL


@dataclasses.dataclass(frozen=True, slots=True)
class DueSubscription:
    id: int
    watch_id: int
    watch_name: str
    source: observation_model.SourceDescriptor
    criteria: tuple[watch_model.Criterion, ...] = ()


@dataclasses.dataclass(frozen=True, slots=True)
class SweepSummary:
    scanned: int
    succeeded: int
    failed: int


@dataclasses.dataclass(frozen=True, slots=True)
class RegisteredTask:
    type: str
    host: str
    endpoint: str
    cron: str | None


@dataclasses.dataclass(frozen=True, slots=True)
class TaskRegistration:
    host: str
    endpoint: str
    cron: str

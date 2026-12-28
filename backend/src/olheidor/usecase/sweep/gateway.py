"""Outbound ports for the sweep: due subscriptions, scans, source adapters and the scheduler."""

from __future__ import annotations

import datetime
from typing import Protocol

from olheidor.usecase.commons import exceptions
from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model as observation_model
from olheidor.usecase.sweep import model


class ISweepRepository(Protocol):
    async def close_stale_running_scans(self, now: datetime.datetime) -> int:
        """Close every leftover RUNNING scan as FAILURE and return how many were closed."""
        ...

    async def list_due_subscriptions(self, now: datetime.datetime) -> list[model.DueSubscription]:
        """Return the active, unretired subscriptions whose next scan is due."""
        ...

    async def begin_scan(self, subscription_id: int, *, now: datetime.datetime) -> int:
        """Close any stale RUNNING scan for the subscription as FAILURE, then spawn one RUNNING scan."""
        ...

    async def finish_scan(
        self,
        scan_id: int,
        subscription_id: int,
        *,
        finished_at: datetime.datetime,
        next_scan_at: datetime.datetime,
        status: model.ScanStatus,
        coverage: model.Coverage,
        hit_count: int,
        error_message: str | None,
    ) -> None:
        """Close the scan with its outcome and set the subscription's next scan clock."""
        ...


class ISourceAdapterResolver(Protocol):
    def resolve(self, source: observation_model.SourceDescriptor) -> observation_adapter.ISourceAdapter:
        """Return the platform adapter that reads the given source."""
        ...


class SourceNotConfiguredError(exceptions.DomainError):
    """No adapter is registered for a source's platform."""


class ISweepScheduler(Protocol):
    async def registered_tasks(self) -> list[model.RegisteredTask]:
        """Return the tasks the scheduler already holds for this system."""
        ...

    async def register_periodic(self, registration: model.TaskRegistration) -> None:
        """Register one periodic task with the scheduler."""
        ...


class TaskRegistrationError(exceptions.DomainError):
    """The scheduler refused the task registration or could not be reached."""

"""Sweep orchestration: scan every due subscription once under a 180 s deadline."""

from __future__ import annotations

import asyncio

from olheidor.usecase.commons import asyncx
from olheidor.usecase.commons import time as clock_port
from olheidor.usecase.commons.logging import get_logger
from olheidor.usecase.configuration import transaction
from olheidor.usecase.hits import service as hits_service
from olheidor.usecase.observation import recorder as observation_recorder
from olheidor.usecase.sweep import gateway, model
from olheidor.usecase.watch import model as watch_model

_log = get_logger(__name__)

_ERROR_MESSAGE_LIMIT = 2000


class SweepService:
    def __init__(
        self,
        *,
        repository: gateway.ISweepRepository,
        adapters: gateway.ISourceAdapterResolver,
        recorder: observation_recorder.RecordSourceSnapshot,
        hit_evaluator: hits_service.EvaluateScanHits,
        transactions: transaction.ITransactionTemplate,
        clock: clock_port.IClock,
        deadline_seconds: float = model.SCAN_DEADLINE_SECONDS,
    ) -> None:
        self._repository = repository
        self._adapters = adapters
        self._recorder = recorder
        self._hit_evaluator = hit_evaluator
        self._transactions = transactions
        self._clock = clock
        self._deadline_seconds = deadline_seconds

    async def run(self) -> model.SweepSummary:
        """Scan every due subscription once and return the tick's summary.

        Returns:
            The tick's scanned, succeeded and failed counts.
        """
        now = self._clock.now()
        await self._transactions.execute(lambda: self._repository.close_stale_running_scans(now))
        due = await self._transactions.execute(lambda: self._repository.list_due_subscriptions(now))
        statuses = await asyncx.map_async(due, self._scan)
        succeeded = sum(1 for status in statuses if status is model.ScanStatus.SUCCESS)
        summary = model.SweepSummary(scanned=len(statuses), succeeded=succeeded, failed=len(statuses) - succeeded)
        _log.info(
            "sweep.completed",
            scanned=summary.scanned,
            succeeded=summary.succeeded,
            failed=summary.failed,
        )
        return summary

    async def _scan(self, subscription: model.DueSubscription) -> model.ScanStatus:
        started_at = self._clock.now()
        scan_id = await self._transactions.execute(lambda: self._repository.begin_scan(subscription.id, now=started_at))
        status = model.ScanStatus.SUCCESS
        coverage = model.Coverage.PARTIAL
        hit_count = 0
        error_message: str | None = None
        failure: Exception | None = None
        try:
            async with asyncio.timeout(self._deadline_seconds):
                adapter = self._adapters.resolve(subscription.source)
                recorded = await self._recorder.execute(scan_id, adapter)
                evaluation = await self._hit_evaluator.execute(scan_id)
            coverage = model.coverage_for(recorded.unique_entity_ids, recorded.declared_total)
            hit_count = len(evaluation.hits)
        except TimeoutError:
            status = model.ScanStatus.FAILURE
            error_message = model.SCAN_DEADLINE_ERROR
            failure = TimeoutError(error_message)
        except Exception as error:
            status = model.ScanStatus.FAILURE
            error_message = _error_message(error)
            failure = error
        if failure is not None:
            _log.error(
                "scan.failed",
                exc_info=failure,
                **{
                    "scan.id": scan_id,
                    "subscription.id": subscription.id,
                    "source": subscription.source.slug,
                    "error.type": type(failure).__name__,
                },
            )
        finished_at = self._clock.now()
        await self._transactions.execute(
            lambda: self._repository.finish_scan(
                scan_id,
                subscription.id,
                finished_at=finished_at,
                next_scan_at=watch_model.next_daily_scan(finished_at),
                status=status,
                coverage=coverage,
                hit_count=hit_count,
                error_message=error_message,
            )
        )
        return status


def _error_message(error: Exception) -> str:
    message = str(error).strip() or type(error).__name__
    return message[:_ERROR_MESSAGE_LIMIT]

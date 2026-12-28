"""Sweep orchestration: scan every due subscription once under a 180 s deadline."""

from __future__ import annotations

import asyncio
import collections
import dataclasses
import datetime
import functools

from olheidor.usecase.briefing import model as briefing_model
from olheidor.usecase.briefing import service as briefing_service
from olheidor.usecase.commons import asyncx, exceptions
from olheidor.usecase.commons import request_context as correlation
from olheidor.usecase.commons import time as clock_port
from olheidor.usecase.commons.logging import get_logger
from olheidor.usecase.configuration import transaction
from olheidor.usecase.hits import model as hits_model
from olheidor.usecase.hits import service as hits_service
from olheidor.usecase.observation import recorder as observation_recorder
from olheidor.usecase.sweep import gateway, model
from olheidor.usecase.watch import model as watch_model

_log = get_logger(__name__)


@dataclasses.dataclass(frozen=True, slots=True)
class _StartedScan:
    subscription: model.DueSubscription
    scan_id: int


@dataclasses.dataclass(frozen=True, slots=True)
class _ScanOutcome:
    watch_id: int
    watch_name: str
    source: briefing_model.SourceScanReport


class SweepService:
    def __init__(
        self,
        *,
        repository: gateway.ISweepRepository,
        adapters: gateway.ISourceAdapterResolver,
        recorder: observation_recorder.RecordSourceSnapshot,
        hit_evaluator: hits_service.EvaluateScanHits,
        briefing_delivery: briefing_service.DeliverBriefings,
        transactions: transaction.ITransactionTemplate,
        clock: clock_port.IClock,
        deadline_seconds: float = model.SCAN_DEADLINE_SECONDS,
    ) -> None:
        self._repository = repository
        self._adapters = adapters
        self._recorder = recorder
        self._hit_evaluator = hit_evaluator
        self._briefing_delivery = briefing_delivery
        self._transactions = transactions
        self._clock = clock
        self._deadline_seconds = deadline_seconds

    async def run(self) -> model.SweepSummary:
        """Scan every due subscription once and return the tick's summary.

        Returns:
            The tick's scanned, succeeded and failed counts.
        """
        with correlation.job_context():
            now = self._clock.now()
            await self._transactions.execute(lambda: self._repository.close_stale_running_scans(now))
            due = await self._transactions.execute(lambda: self._repository.list_due_subscriptions(now))
            started = await self._begin_scans(due)
            outcomes = await asyncx.map_async(started, self._scan)
            await self._deliver_briefings(now, outcomes)
            succeeded = sum(1 for outcome in outcomes if outcome.source.status is model.ScanStatus.SUCCESS)
            summary = model.SweepSummary(scanned=len(outcomes), succeeded=succeeded, failed=len(outcomes) - succeeded)
            _log.info(
                "sweep.completed",
                scanned=summary.scanned,
                succeeded=summary.succeeded,
                failed=summary.failed,
            )
            return summary

    async def _begin_scans(self, due: list[model.DueSubscription]) -> list[_StartedScan]:
        started: list[_StartedScan] = []
        for subscription in due:
            started_at = self._clock.now()
            begin = functools.partial(self._repository.begin_scan, subscription.id, now=started_at)
            scan_id = await self._transactions.execute(begin)
            started.append(_StartedScan(subscription=subscription, scan_id=scan_id))
        return started

    async def _scan(self, started: _StartedScan) -> _ScanOutcome:
        subscription = started.subscription
        scan_id = started.scan_id
        status = model.ScanStatus.SUCCESS
        coverage = model.Coverage.PARTIAL
        hit_count = 0
        evaluation: hits_model.ScanEvaluation | None = None
        error_message: str | None = None
        failure: Exception | None = None
        try:
            async with asyncio.timeout(self._deadline_seconds):
                adapter = self._adapters.resolve(subscription.source)
                recorded = await self._recorder.execute(scan_id, adapter, subscription.criteria)
                evaluation = await self._hit_evaluator.execute(scan_id)
            coverage = model.coverage_for(recorded.unique_entity_ids, recorded.declared_total)
            hit_count = len(evaluation.hits)
        except TimeoutError:
            status = model.ScanStatus.FAILURE
            error_message = model.SCAN_DEADLINE_ERROR
            failure = TimeoutError(error_message)
        except Exception as error:
            status = model.ScanStatus.FAILURE
            error_message = exceptions.error_message(error)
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
        return _ScanOutcome(
            watch_id=subscription.watch_id,
            watch_name=subscription.watch_name,
            source=briefing_model.SourceScanReport(
                source_slug=subscription.source.slug,
                source_name=subscription.source.name,
                status=status,
                error_message=error_message,
                evaluation=evaluation,
            ),
        )

    async def _deliver_briefings(self, scan_time: datetime.datetime, outcomes: list[_ScanOutcome]) -> None:
        grouped: collections.defaultdict[int, list[_ScanOutcome]] = collections.defaultdict(list)
        for outcome in outcomes:
            grouped[outcome.watch_id].append(outcome)
        for watch_id, watch_outcomes in grouped.items():
            report = briefing_model.WatchScanReport(
                watch_id=watch_id,
                watch_name=watch_outcomes[0].watch_name,
                scan_time=scan_time,
                sources=tuple(outcome.source for outcome in watch_outcomes),
            )
            await self._briefing_delivery.deliver(report)

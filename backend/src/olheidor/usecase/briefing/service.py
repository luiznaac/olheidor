"""Deliver one watch's composed briefing; record one error row on failure, never retry."""

from __future__ import annotations

from olheidor.usecase.briefing import gateway as briefing_gateway
from olheidor.usecase.briefing import model
from olheidor.usecase.commons import exceptions, logging
from olheidor.usecase.commons import time as clock_port
from olheidor.usecase.configuration import transaction

_log = logging.get_logger(__name__)


class DeliverBriefings:
    def __init__(
        self,
        *,
        gateway: briefing_gateway.IBriefingGateway,
        errors: briefing_gateway.IBriefingErrorRepository,
        transactions: transaction.ITransactionTemplate,
        clock: clock_port.IClock,
    ) -> None:
        self._gateway = gateway
        self._errors = errors
        self._transactions = transactions
        self._clock = clock

    async def deliver(self, report: model.WatchScanReport) -> None:
        """Compose, send and account for one watch's briefing.

        Zero hits send nothing; a failed send records one error row and is not retried.

        Args:
            report: The watch's scan time and per-source outcomes for one sweep tick.
        """
        briefing = model.compose_briefing(report)
        if briefing is None:
            return
        try:
            await self._gateway.send(briefing, sent_at=self._clock.now())
        except briefing_gateway.BriefingDeliveryError as error:
            _log.error(
                "briefing.failed",
                exc_info=error,
                **{
                    "watch.id": briefing.watch_id,
                    "briefing.request_id": briefing.request_id,
                    "error.type": type(error).__name__,
                },
            )
            await self._record_error(briefing, error)
            return
        _log.info(
            "briefing.posted",
            **{
                "watch.id": briefing.watch_id,
                "briefing.request_id": briefing.request_id,
                "hits": briefing.hit_count,
            },
        )

    async def _record_error(self, briefing: model.Briefing, error: briefing_gateway.BriefingDeliveryError) -> None:
        message = exceptions.error_message(error)
        created_at = self._clock.now()
        await self._transactions.execute(
            lambda: self._errors.record_error(
                watch_id=briefing.watch_id,
                request_id=briefing.request_id,
                error_message=message,
                created_at=created_at,
            )
        )

"""Evaluate one scan's stored observations into hits, suspects and the health remainder."""

from __future__ import annotations

from olheidor.usecase.commons.logging import get_logger
from olheidor.usecase.configuration.transaction import ITransactionTemplate
from olheidor.usecase.hits import gateway, model

_log = get_logger(__name__)


class EvaluateScanHits:
    def __init__(
        self,
        *,
        repository: gateway.IHitRepository,
        transactions: ITransactionTemplate,
    ) -> None:
        self._repository = repository
        self._transactions = transactions

    async def execute(self, scan_id: int) -> model.ScanEvaluation:
        """Load, evaluate, mark suspect observations and report the scan's result.

        Args:
            scan_id: The scan whose observations are evaluated.

        Returns:
            The scan's hits, suspect observations, health remainder and unmatched criterion count.

        Raises:
            ResourceNotFoundError: If the scan or its watch/source rows are missing.
        """

        async def block() -> model.ScanEvaluation:
            subject = await self._repository.load_scan_subject(scan_id)
            evaluation = model.evaluate_scan(subject)
            if evaluation.suspects:
                await self._repository.mark_suspects(tuple(suspect.observation_id for suspect in evaluation.suspects))
            return evaluation

        evaluation = await self._transactions.execute(block)
        _report(evaluation)
        return evaluation


def _report(evaluation: model.ScanEvaluation) -> None:
    common = {
        "scan.id": evaluation.scan_id,
        "subscription.id": evaluation.subscription_id,
        "source": evaluation.source_slug,
    }
    _log.info(
        "scan.evaluated",
        **common,
        hits=len(evaluation.hits),
        suspects=len(evaluation.suspects),
        unmatched_criteria=evaluation.unmatched_criteria,
    )
    for suspect in evaluation.suspects:
        _log.warning(
            "observation.suspect",
            **common,
            **{
                "observation.id": suspect.observation_id,
                "entity.id": suspect.entity_id,
                "deviation_percent": None if suspect.deviation_percent is None else str(suspect.deviation_percent),
            },
        )

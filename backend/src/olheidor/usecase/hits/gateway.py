"""Outbound ports for scan hit evaluation."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from olheidor.usecase.hits import model


class IHitRepository(Protocol):
    async def load_scan_subject(self, scan_id: int) -> model.ScanSubject:
        """Load the scan's watch revision, source coverage and entity observation history."""
        ...

    async def mark_suspects(self, observation_ids: Sequence[int]) -> None:
        """Mark the given observations as suspect."""
        ...

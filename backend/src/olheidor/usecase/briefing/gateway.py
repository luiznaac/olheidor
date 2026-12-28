"""Outbound ports for briefing delivery and its error record."""

from __future__ import annotations

import datetime
from typing import Protocol

from olheidor.usecase.briefing import model
from olheidor.usecase.commons import exceptions


class BriefingDeliveryError(exceptions.DomainError):
    """A briefing POST failed; the caller records one error row and does not retry."""


class IBriefingGateway(Protocol):
    async def send(self, briefing: model.Briefing, *, sent_at: datetime.datetime) -> None:
        """POST one composed briefing to the briefing webhook route."""
        ...


class IBriefingErrorRepository(Protocol):
    async def record_error(
        self,
        *,
        watch_id: int,
        request_id: str,
        error_message: str,
        created_at: datetime.datetime,
    ) -> None:
        """Store one failed briefing POST's error row."""
        ...

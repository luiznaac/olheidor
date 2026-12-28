"""Outbound port for writing one source snapshot into the observation store."""

from __future__ import annotations

import datetime
from collections.abc import Sequence
from typing import Protocol

from olheidor.usecase.observation import model


class IObservationStore(Protocol):
    async def ensure_source(self, source: model.SourceDescriptor, observed_at: datetime.datetime) -> int:
        """Return the source row id, creating the source when its slug is new."""
        ...

    async def ensure_attributes(self, attributes: Sequence[model.AttributeDefinition]) -> dict[str, int]:
        """Return the attribute row id keyed by code, creating missing definitions."""
        ...

    async def replace_coverage(self, source_id: int, attribute_ids: Sequence[int]) -> None:
        """Replace the source's coverage rows with the declared attribute ids."""
        ...

    async def record_observation(self, record: model.ObservationRecord) -> None:
        """Store one entity's observation, its values and its current entity values."""
        ...

"""Inbound port for a platform adapter that reads one source."""

from __future__ import annotations

from typing import Protocol

from olheidor.usecase.commons import exceptions
from olheidor.usecase.observation import model
from olheidor.usecase.watch import model as watch_model


class SourceReadError(exceptions.DomainError):
    """A source could not be read or returned a payload the adapter cannot trust."""


class ISourceAdapter(Protocol):
    @property
    def descriptor(self) -> model.SourceDescriptor:
        """Identify the source this adapter writes rows for."""
        ...

    @property
    def attributes(self) -> tuple[model.AttributeDefinition, ...]:
        """Declare the attributes this source supplies (its coverage)."""
        ...

    @property
    def read_path(self) -> str:
        """Declare the read path this adapter uses to reach the source."""
        ...

    async def read(self, criteria: watch_model.Criteria = ()) -> model.SourceSnapshot:
        """Read the source and return its entity observations, narrowed by the watch criteria."""
        ...

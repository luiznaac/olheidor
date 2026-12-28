"""Domain exception hierarchy. Adapters map these to transport errors (HTTP, etc)."""

from __future__ import annotations


class DomainError(Exception):
    """Base class for every error the core raises deliberately."""


class ResourceNotFoundError(DomainError):
    def __init__(self, resource: str, identifier: str) -> None:
        super().__init__(f"{resource} not found: {identifier}")
        self.resource = resource
        self.identifier = identifier


class InvalidArgumentError(DomainError):
    pass


class DataIntegrityError(DomainError):
    """A stored row violates an invariant the schema should have prevented."""


class UnauthorizedError(DomainError):
    """A caller did not present a valid credential."""


class ConfigurationError(DomainError):
    """A required runtime configuration value is missing."""


def error_message(error: Exception, *, limit: int = 2000) -> str:
    """Return a bounded message for a caught error, falling back to its class name."""
    message = str(error).strip() or type(error).__name__
    return message[:limit]

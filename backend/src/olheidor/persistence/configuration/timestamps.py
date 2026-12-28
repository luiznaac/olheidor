"""UTC-naive timestamp conversion shared by persistence repositories."""

from __future__ import annotations

import datetime


def to_db(instant: datetime.datetime) -> datetime.datetime:
    """Return a naive UTC datetime for a MySQL DATETIME column."""
    if instant.tzinfo is None:
        return instant
    return instant.astimezone(datetime.UTC).replace(tzinfo=None)

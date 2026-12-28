"""Pure watch-domain logic: the daily 06:00 scan clock."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from olheidor.usecase.watch.model import next_daily_scan


def test_next_daily_scan_before_six_is_the_same_day_at_six_utc() -> None:
    now = datetime(2026, 12, 27, 5, 59, 30, tzinfo=UTC)

    assert next_daily_scan(now) == datetime(2026, 12, 27, 6, 0, tzinfo=UTC)


def test_next_daily_scan_at_or_after_six_rolls_to_the_next_day() -> None:
    assert next_daily_scan(datetime(2026, 12, 27, 6, 0, tzinfo=UTC)) == datetime(2026, 12, 28, 6, 0, tzinfo=UTC)
    assert next_daily_scan(datetime(2026, 12, 27, 23, 30, tzinfo=UTC)) == datetime(2026, 12, 28, 6, 0, tzinfo=UTC)


def test_next_daily_scan_converts_a_non_utc_offset_to_utc_first() -> None:
    brazil = timezone(timedelta(hours=-3))
    now = datetime(2026, 12, 27, 2, 0, tzinfo=brazil)

    assert next_daily_scan(now) == datetime(2026, 12, 27, 6, 0, tzinfo=UTC)

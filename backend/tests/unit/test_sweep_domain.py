"""Pure sweep-domain rules: the 180 s deadline and the coverage verdict."""

from __future__ import annotations

from olheidor.usecase.sweep import model


def test_the_scan_deadline_is_180_seconds() -> None:
    assert model.SCAN_DEADLINE_SECONDS == 180


def test_coverage_is_complete_only_when_unique_ids_equal_the_declared_total() -> None:
    assert model.coverage_for(3, 3) is model.Coverage.COMPLETE
    assert model.coverage_for(2, 3) is model.Coverage.PARTIAL
    assert model.coverage_for(4, 3) is model.Coverage.PARTIAL
    assert model.coverage_for(0, 0) is model.Coverage.COMPLETE
    assert model.coverage_for(3, None) is model.Coverage.PARTIAL

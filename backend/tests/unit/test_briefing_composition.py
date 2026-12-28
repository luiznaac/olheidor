"""Briefing composition: grouping, ordering, headers, footer and numbered parts."""

from __future__ import annotations

import datetime
import decimal
import uuid

from olheidor.usecase.briefing import model as briefing_model
from olheidor.usecase.hits import model as hits_model
from olheidor.usecase.sweep import model as sweep_model
from olheidor.usecase.watch import model as watch_model
from tests import fixtures

AT = datetime.datetime(2026, 12, 28, 6, 0, 5, tzinfo=datetime.UTC)


def _hit(
    entity_id: int,
    title: str,
    *,
    price: str | None = "100.00",
    list_price: str | None = None,
    triggers: tuple[watch_model.Trigger, ...] = (),
    drop_amount: str | None = None,
    drop_percent: str | None = None,
    standing_discount_percent: str | None = None,
) -> hits_model.Hit:
    values: dict[str, object] = {} if price is None else {"price": fixtures.money_value(price)}
    if list_price is not None:
        values["list_price"] = fixtures.money_value(list_price)
    return hits_model.Hit(
        entity_id=entity_id,
        source_entity_id=f"entity-{entity_id}",
        url=f"https://shop.example/{entity_id}",
        title=title,
        observation_id=entity_id,
        triggers=triggers,
        values=values,
        drop_amount=None if drop_amount is None else decimal.Decimal(drop_amount),
        drop_percent=None if drop_percent is None else decimal.Decimal(drop_percent),
        standing_discount_percent=(
            None if standing_discount_percent is None else decimal.Decimal(standing_discount_percent)
        ),
    )


def _evaluation(
    source_slug: str,
    *,
    hits: tuple[hits_model.Hit, ...] = (),
    remainder: tuple[hits_model.RemainderEntry, ...] = (),
    unmatched_criteria: int = 0,
) -> hits_model.ScanEvaluation:
    return hits_model.ScanEvaluation(
        scan_id=1,
        subscription_id=1,
        source_slug=source_slug,
        hits=hits,
        suspects=(),
        remainder=remainder,
        unmatched_criteria=unmatched_criteria,
    )


def _source(
    slug: str = "shop-a",
    name: str = "Shop A",
    *,
    status: sweep_model.ScanStatus = sweep_model.ScanStatus.SUCCESS,
    error_message: str | None = None,
    evaluation: hits_model.ScanEvaluation | None = None,
) -> briefing_model.SourceScanReport:
    return briefing_model.SourceScanReport(
        source_slug=slug,
        source_name=name,
        status=status,
        error_message=error_message,
        evaluation=evaluation,
    )


def _report(
    sources: tuple[briefing_model.SourceScanReport, ...],
    *,
    watch_id: int = 1,
    watch_name: str = "Coffee",
    scan_time: datetime.datetime = AT,
) -> briefing_model.WatchScanReport:
    return briefing_model.WatchScanReport(
        watch_id=watch_id,
        watch_name=watch_name,
        scan_time=scan_time,
        sources=sources,
    )


def test_zero_hits_composes_no_briefing() -> None:
    report = _report(
        (
            _source("shop-a", "Shop A", evaluation=_evaluation("shop-a")),
            _source("shop-b", "Shop B", evaluation=_evaluation("shop-b")),
        )
    )

    assert briefing_model.compose_briefing(report) is None


def test_zero_hits_with_a_failed_source_still_composes_no_briefing() -> None:
    report = _report(
        (
            _source("shop-a", "Shop A", evaluation=_evaluation("shop-a")),
            _source(
                "shop-b",
                "Shop B",
                status=sweep_model.ScanStatus.FAILURE,
                error_message="store unreachable",
            ),
        )
    )

    assert briefing_model.compose_briefing(report) is None


def test_composes_watch_name_scan_time_sentence_and_grouped_ordered_hits() -> None:
    new_trigger = watch_model.Trigger(type="new")
    drop_trigger = watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("10"))
    source_a = _evaluation(
        "shop-a",
        hits=(
            _hit(1, "Alpha", triggers=(new_trigger,)),
            _hit(2, "Beta", triggers=(drop_trigger,), drop_amount="20.00", drop_percent="20.00"),
            _hit(3, "Gamma", triggers=(drop_trigger,), drop_amount="40.00", drop_percent="40.00"),
        ),
    )
    source_b = _evaluation("shop-b")
    source_c = _evaluation(
        "shop-c",
        hits=(_hit(4, "Delta", triggers=(new_trigger,)),),
    )

    briefing = briefing_model.compose_briefing(
        _report(
            (
                _source("shop-a", "Shop A", evaluation=source_a),
                _source("shop-b", "Shop B", evaluation=source_b),
                _source("shop-c", "Shop C", evaluation=source_c),
            )
        )
    )

    assert briefing is not None
    assert briefing.watch_name == "Coffee"
    assert briefing.scan_time == AT
    assert briefing.sentence == "4 hits across 2 sources: 2 drops, 2 new listings."
    assert [group.source_name for group in briefing.groups] == ["Shop A", "Shop B", "Shop C"]
    assert [hit.title for hit in briefing.groups[0].hits] == ["Gamma", "Beta", "Alpha"]
    assert briefing.groups[1].hits == ()
    assert [hit.title for hit in briefing.groups[2].hits] == ["Delta"]
    assert "Coffee — 2026-12-28 06:00:05 UTC" in briefing.text
    assert briefing.sentence in briefing.text
    assert "Shop A · 3" in briefing.text
    assert "Shop B · 0" in briefing.text
    assert "Shop C · 1" in briefing.text


def test_new_listings_sort_after_drops_and_a_standing_discount_folds_into_the_new_hit() -> None:
    new_trigger = watch_model.Trigger(type="new")
    drop_trigger = watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("10"))
    source = _evaluation(
        "shop-a",
        hits=(
            _hit(1, "New only", triggers=(new_trigger,)),
            _hit(
                2,
                "Bixo 1 kg",
                price="155.72",
                triggers=(new_trigger, drop_trigger),
                drop_amount="34.18",
                drop_percent="18.00",
                standing_discount_percent="18.00",
            ),
            _hit(
                3,
                "Standing only",
                price="155.72",
                list_price="189.90",
                triggers=(new_trigger,),
                standing_discount_percent="18.00",
            ),
        ),
    )

    briefing = briefing_model.compose_briefing(_report((_source("shop-a", "Shop A", evaluation=source),)))

    assert briefing is not None
    hits = briefing.groups[0].hits
    assert [hit.title for hit in hits] == ["Bixo 1 kg", "Standing only", "New only"]
    standing_line = next(line for line in briefing.text.splitlines() if "Bixo 1 kg" in line)
    assert standing_line == "• [Bixo 1 kg](https://shop.example/2) · R$ 155,72 · new · 18% off list"


def test_health_footer_lists_failed_sources_and_unmatched_remainder_counts() -> None:
    new_trigger = watch_model.Trigger(type="new")
    source_a = _evaluation("shop-a", hits=(_hit(1, "Alpha", triggers=(new_trigger,)),))
    source_b_rest = _evaluation(
        "shop-c", remainder=(hits_model.RemainderEntry(attribute="rooms", unmatched_entities=3),)
    )

    briefing = briefing_model.compose_briefing(
        _report(
            (
                _source("shop-a", "Shop A", evaluation=source_a),
                _source(
                    "shop-b",
                    "Shop B",
                    status=sweep_model.ScanStatus.FAILURE,
                    error_message="store unreachable",
                ),
                _source(
                    "shop-c",
                    "Shop C",
                    evaluation=source_b_rest,
                ),
            )
        )
    )

    assert briefing is not None
    assert [group.source_name for group in briefing.groups] == ["Shop A", "Shop C"]
    texts = [issue.text for issue in briefing.health]
    assert texts == [
        "Shop B failed: store unreachable",
        "Shop C could not match rooms for 3 entities",
    ]
    assert "Health" in briefing.text
    for text in texts:
        assert text in briefing.text


def test_long_briefings_are_split_into_numbered_parts_with_the_footer_only_on_the_last_part() -> None:
    new_trigger = watch_model.Trigger(type="new")
    hits = tuple(
        _hit(
            index,
            f"Very long coffee title number {index:02d} " + "with a long descriptive tail " * 2,
            triggers=(new_trigger,),
        )
        for index in range(1, 50)
    )
    report = _report(
        (
            _source("shop-a", "Shop A", evaluation=_evaluation("shop-a", hits=hits)),
            _source(
                "shop-b",
                "Shop B",
                status=sweep_model.ScanStatus.FAILURE,
                error_message="store unreachable",
            ),
        )
    )

    briefing = briefing_model.compose_briefing(report)

    assert briefing is not None
    assert len(briefing.parts) > 1
    total = len(briefing.parts)
    for index, part in enumerate(briefing.parts, start=1):
        assert part.startswith(f"({index}/{total})\n")
        assert len(part) <= 2000
    footer = "Health"
    footer_parts = [index for index, part in enumerate(briefing.parts) if footer in part]
    assert footer_parts == [total - 1]
    assert "Shop B failed: store unreachable" in briefing.parts[-1]


def test_derived_request_id_is_stable_per_watch_and_scan_time_and_distinct_otherwise() -> None:
    new_trigger = watch_model.Trigger(type="new")
    sources = (
        _source(
            "shop-a", "Shop A", evaluation=_evaluation("shop-a", hits=(_hit(1, "Alpha", triggers=(new_trigger,)),))
        ),
    )
    report = _report(sources)

    first = briefing_model.compose_briefing(report)
    again = briefing_model.compose_briefing(report)
    later = briefing_model.compose_briefing(_report(sources, scan_time=AT + datetime.timedelta(days=1)))
    other_watch = briefing_model.compose_briefing(_report(sources, watch_id=2))

    assert first is not None
    assert again is not None
    assert later is not None
    assert other_watch is not None
    assert first.request_id == again.request_id
    assert first.request_id != later.request_id
    assert first.request_id != other_watch.request_id
    assert uuid.UUID(first.request_id)

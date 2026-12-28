"""Hit evaluation over stored observations: criteria, triggers, drops, suspects and remainder."""

from __future__ import annotations

import decimal
from collections.abc import Sequence

from olheidor.usecase.hits import model as hits_model
from olheidor.usecase.observation import model as observation_model
from olheidor.usecase.watch import model as watch_model
from tests import fixtures


def _enum(value: str) -> observation_model.TypedValue:
    return observation_model.TypedValue(enum=value)


def _history(
    entity_id: int,
    current: hits_model.ObservationSnapshot,
    *,
    previous: hits_model.ObservationSnapshot | None = None,
    baseline: hits_model.ObservationSnapshot | None = None,
) -> hits_model.EntityHistory:
    return hits_model.EntityHistory(
        entity_id=entity_id,
        source_entity_id=f"entity-{entity_id}",
        url=f"https://shop.example/{entity_id}",
        title=f"Item {entity_id}",
        current=current,
        previous=previous,
        baseline=baseline,
    )


def _subject(
    entities: Sequence[hits_model.EntityHistory],
    *,
    criteria: Sequence[watch_model.Criterion] = (),
    triggers: Sequence[watch_model.Trigger] = (watch_model.Trigger(type="new"),),
    covered_attributes: frozenset[str] = frozenset({"price"}),
) -> hits_model.ScanSubject:
    return hits_model.ScanSubject(
        scan_id=1,
        subscription_id=2,
        watch_id=3,
        source_slug="shop-a",
        criteria=tuple(criteria),
        triggers=tuple(triggers),
        covered_attributes=covered_attributes,
        entities=tuple(entities),
    )


def test_new_trigger_fires_on_first_sighting_and_criteria_gate_every_trigger() -> None:
    subject = _subject(
        [
            _history(
                1,
                fixtures.observation_snapshot(11, {"price": fixtures.money_value("70.00"), "category": _enum("CAFÉS")}),
            ),
            _history(
                2,
                fixtures.observation_snapshot(12, {"price": fixtures.money_value("90.00"), "category": _enum("CAFÉS")}),
            ),
        ],
        criteria=(
            watch_model.Criterion(attribute="price", operator="lte", value=decimal.Decimal("80")),
            watch_model.Criterion(attribute="category", operator="eq", value="CAFÉS"),
        ),
        triggers=(watch_model.Trigger(type="new"),),
        covered_attributes=frozenset({"price", "category"}),
    )

    evaluation = hits_model.evaluate_scan(subject)

    assert [hit.entity_id for hit in evaluation.hits] == [1]
    assert evaluation.hits[0].triggers == (watch_model.Trigger(type="new"),)
    assert evaluation.suspects == ()
    assert evaluation.remainder == ()
    assert evaluation.unmatched_criteria == 0


def _existing(price: str = "80.00", previous_price: str = "100.00") -> list[hits_model.EntityHistory]:
    previous = fixtures.observation_snapshot(1, {"price": fixtures.money_value(previous_price)})
    current = fixtures.observation_snapshot(2, {"price": fixtures.money_value(price)})
    return [_history(1, current, previous=previous, baseline=previous)]


def test_drop_in_percent_and_reais_fires_at_the_threshold() -> None:
    percent_at = watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("20"))
    percent_above = watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("20.01"))
    reais_at = watch_model.Trigger(type="drop", attribute="price", value=decimal.Decimal("20"))
    reais_above = watch_model.Trigger(type="drop", attribute="price", value=decimal.Decimal("20.01"))

    hits = hits_model.evaluate_scan(_subject(_existing(), triggers=(percent_at,))).hits
    assert len(hits) == 1
    assert hits[0].drop_amount == decimal.Decimal("20")
    assert hits[0].drop_percent == decimal.Decimal("20")

    assert hits_model.evaluate_scan(_subject(_existing(), triggers=(percent_above,))).hits == ()
    assert len(hits_model.evaluate_scan(_subject(_existing(), triggers=(reais_at,))).hits) == 1
    assert hits_model.evaluate_scan(_subject(_existing(), triggers=(reais_above,))).hits == ()


def test_a_declared_gap_counts_as_a_drop_and_a_standing_discount_folds_into_new_once() -> None:
    first = fixtures.observation_snapshot(
        1, {"price": fixtures.money_value("100.00"), "list_price": fixtures.money_value("120.00")}
    )
    first_history = _history(1, first)
    new_and_drop = (
        watch_model.Trigger(type="new"),
        watch_model.Trigger(type="drop", attribute="price", value=decimal.Decimal("20")),
    )

    first_evaluation = hits_model.evaluate_scan(
        _subject([first_history], triggers=new_and_drop, covered_attributes=frozenset({"price", "list_price"}))
    )

    assert len(first_evaluation.hits) == 1
    hit = first_evaluation.hits[0]
    assert hit.triggers == new_and_drop
    assert hit.drop_amount == decimal.Decimal("20.00")
    assert hit.standing_discount_percent == decimal.Decimal("16.67")

    later = fixtures.observation_snapshot(
        2, {"price": fixtures.money_value("100.00"), "list_price": fixtures.money_value("120.00")}
    )
    later_history = _history(1, later, previous=first, baseline=first)
    assert (
        hits_model.evaluate_scan(
            _subject([later_history], triggers=new_and_drop, covered_attributes=frozenset({"price", "list_price"}))
        ).hits
        == ()
    )


def test_a_standing_discount_attaches_only_to_a_new_hit() -> None:
    first = fixtures.observation_snapshot(
        1,
        {"price": fixtures.money_value("100.00"), "list_price": fixtures.money_value("120.00")},
    )
    drop_only = watch_model.Trigger(type="drop", attribute="price", value=decimal.Decimal("20"))

    evaluation = hits_model.evaluate_scan(
        _subject(
            [_history(1, first)],
            triggers=(drop_only,),
            covered_attributes=frozenset({"price", "list_price"}),
        )
    )

    assert len(evaluation.hits) == 1
    assert evaluation.hits[0].standing_discount_percent is None


def test_gap_growth_counts_as_a_drop_and_the_standing_discount_marks_the_new_hit() -> None:
    first = fixtures.observation_snapshot(
        1, {"price": fixtures.money_value("100.00"), "list_price": fixtures.money_value("120.00")}
    )
    first_history = _history(1, first)
    new_evaluation = hits_model.evaluate_scan(
        _subject(
            [first_history],
            triggers=(watch_model.Trigger(type="new"),),
            covered_attributes=frozenset({"price", "list_price"}),
        )
    )
    assert new_evaluation.hits[0].standing_discount_percent == decimal.Decimal("16.67")

    later = fixtures.observation_snapshot(
        2, {"price": fixtures.money_value("100.00"), "list_price": fixtures.money_value("140.00")}
    )
    later_history = _history(1, later, previous=first, baseline=first)
    drop_evaluation = hits_model.evaluate_scan(
        _subject(
            [later_history],
            triggers=(watch_model.Trigger(type="drop", attribute="price", value=decimal.Decimal("20")),),
            covered_attributes=frozenset({"price", "list_price"}),
        )
    )
    assert len(drop_evaluation.hits) == 1
    assert drop_evaluation.hits[0].drop_amount == decimal.Decimal("20.00")
    assert drop_evaluation.hits[0].standing_discount_percent is None


def test_drop_percent_compares_the_unrounded_percentage_against_the_threshold() -> None:
    previous = fixtures.observation_snapshot(1, {"price": fixtures.money_value("100.01")})
    current = fixtures.observation_snapshot(2, {"price": fixtures.money_value("80.01")})
    history = _history(1, current, previous=previous, baseline=previous)

    percent = watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("20"))
    reais = watch_model.Trigger(type="drop", attribute="price", value=decimal.Decimal("20"))

    assert hits_model.evaluate_scan(_subject([history], triggers=(percent,))).hits == ()
    assert len(hits_model.evaluate_scan(_subject([history], triggers=(reais,))).hits) == 1


def test_a_drop_is_not_compared_across_units() -> None:
    previous = fixtures.observation_snapshot(1, {"price": fixtures.money_value("100.00"), "unit": _enum("kg")})
    current = fixtures.observation_snapshot(2, {"price": fixtures.money_value("50.00"), "unit": _enum("un")})
    trigger = watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("20"))

    evaluation = hits_model.evaluate_scan(
        _subject(
            [_history(1, current, previous=previous, baseline=previous)],
            triggers=(trigger,),
            covered_attributes=frozenset({"price", "unit"}),
        )
    )

    assert evaluation.hits == ()
    assert evaluation.suspects == ()


def test_a_large_swing_across_units_is_not_suspect() -> None:
    previous = fixtures.observation_snapshot(1, {"price": fixtures.money_value("100.00"), "unit": _enum("kg")})
    current = fixtures.observation_snapshot(2, {"price": fixtures.money_value("200.00"), "unit": _enum("un")})
    trigger = watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("20"))

    evaluation = hits_model.evaluate_scan(
        _subject(
            [_history(1, current, previous=previous, baseline=previous)],
            triggers=(trigger,),
            covered_attributes=frozenset({"price", "unit"}),
        )
    )

    assert evaluation.hits == ()
    assert evaluation.suspects == ()


def test_a_unit_added_between_observations_is_not_compared_with_the_unitless_one() -> None:
    previous = fixtures.observation_snapshot(1, {"price": fixtures.money_value("100.00")})
    current = fixtures.observation_snapshot(2, {"price": fixtures.money_value("50.00"), "unit": _enum("kg")})
    trigger = watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("20"))

    evaluation = hits_model.evaluate_scan(
        _subject(
            [_history(1, current, previous=previous, baseline=previous)],
            triggers=(trigger,),
            covered_attributes=frozenset({"price", "unit"}),
        )
    )

    assert evaluation.hits == ()
    assert evaluation.suspects == ()


def test_the_same_unit_still_fires_a_drop() -> None:
    previous = fixtures.observation_snapshot(1, {"price": fixtures.money_value("100.00"), "unit": _enum("kg")})
    current = fixtures.observation_snapshot(2, {"price": fixtures.money_value("50.00"), "unit": _enum("kg")})
    trigger = watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("20"))

    evaluation = hits_model.evaluate_scan(
        _subject(
            [_history(1, current, previous=previous, baseline=previous)],
            triggers=(trigger,),
            covered_attributes=frozenset({"price", "unit"}),
        )
    )

    assert len(evaluation.hits) == 1
    assert evaluation.hits[0].drop_amount == decimal.Decimal("50.00")
    assert evaluation.hits[0].drop_percent == decimal.Decimal("50.00")


def test_a_unit_bearing_numeric_criterion_and_below_only_apply_when_the_watch_pins_a_unit() -> None:
    entity = _history(1, fixtures.observation_snapshot(1, {"price": fixtures.money_value("5.00"), "unit": _enum("kg")}))
    price_criterion = watch_model.Criterion(attribute="price", operator="lte", value=decimal.Decimal("10"))
    unit_criterion = watch_model.Criterion(attribute="unit", operator="eq", value="kg")
    below = watch_model.Trigger(type="below", attribute="price", value=decimal.Decimal("10"))
    new = watch_model.Trigger(type="new")

    unpinned = hits_model.evaluate_scan(
        _subject(
            [entity],
            criteria=(price_criterion,),
            triggers=(below, new),
            covered_attributes=frozenset({"price", "unit"}),
        )
    )
    pinned = hits_model.evaluate_scan(
        _subject(
            [entity],
            criteria=(price_criterion, unit_criterion),
            triggers=(below, new),
            covered_attributes=frozenset({"price", "unit"}),
        )
    )

    assert unpinned.hits == ()
    assert len(pinned.hits) == 1
    assert pinned.hits[0].triggers == (below, new)


def test_a_price_increase_is_stored_but_fires_nothing() -> None:
    previous = fixtures.observation_snapshot(1, {"price": fixtures.money_value("100.00")})
    current = fixtures.observation_snapshot(2, {"price": fixtures.money_value("110.00")})
    triggers = (
        watch_model.Trigger(type="new"),
        watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("5")),
        watch_model.Trigger(type="drop", attribute="price", value=decimal.Decimal("5")),
        watch_model.Trigger(type="below", attribute="price", value=decimal.Decimal("80")),
    )

    evaluation = hits_model.evaluate_scan(
        _subject([_history(1, current, previous=previous, baseline=previous)], triggers=triggers)
    )

    assert evaluation.hits == ()
    assert evaluation.suspects == ()


def test_below_fires_strictly_under_the_value_and_triggers_combine_by_or_into_one_hit() -> None:
    below = watch_model.Trigger(type="below", attribute="price", value=decimal.Decimal("80"))
    under = _history(1, fixtures.observation_snapshot(1, {"price": fixtures.money_value("79.99")}))
    at_value = _history(2, fixtures.observation_snapshot(2, {"price": fixtures.money_value("80.00")}))
    over = _history(3, fixtures.observation_snapshot(3, {"price": fixtures.money_value("80.01")}))

    under_hit = hits_model.evaluate_scan(_subject([under], triggers=(below,))).hits
    assert len(under_hit) == 1
    assert under_hit[0].triggers == (below,)

    assert hits_model.evaluate_scan(_subject([at_value], triggers=(below,))).hits == ()
    assert hits_model.evaluate_scan(_subject([over], triggers=(below,))).hits == ()

    both = hits_model.evaluate_scan(_subject([under], triggers=(watch_model.Trigger(type="new"), below))).hits
    assert len(both) == 1
    assert both[0].triggers == (watch_model.Trigger(type="new"), below)


def test_one_hit_per_entity_per_scan_even_with_repeated_observations() -> None:
    same = _history(1, fixtures.observation_snapshot(1, {"price": fixtures.money_value("70.00")}))
    triggers = (
        watch_model.Trigger(type="new"),
        watch_model.Trigger(type="below", attribute="price", value=decimal.Decimal("80")),
    )

    evaluation = hits_model.evaluate_scan(_subject([same, same], triggers=triggers))

    assert len(evaluation.hits) == 1


def test_an_observation_more_than_60_percent_away_is_suspect_and_never_fires() -> None:
    previous = fixtures.observation_snapshot(1, {"price": fixtures.money_value("100.00")})
    suspect = fixtures.observation_snapshot(2, {"price": fixtures.money_value("161.00")})
    triggers = (
        watch_model.Trigger(type="new"),
        watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("5")),
        watch_model.Trigger(type="below", attribute="price", value=decimal.Decimal("500")),
    )

    evaluation = hits_model.evaluate_scan(
        _subject([_history(1, suspect, previous=previous, baseline=previous)], triggers=triggers)
    )

    assert evaluation.hits == ()
    assert len(evaluation.suspects) == 1
    assert evaluation.suspects[0].observation_id == 2
    assert evaluation.suspects[0].entity_id == 1
    assert evaluation.suspects[0].deviation_percent == decimal.Decimal("61.00")

    at_threshold = fixtures.observation_snapshot(3, {"price": fixtures.money_value("160.00")})
    threshold_eval = hits_model.evaluate_scan(
        _subject([_history(1, at_threshold, previous=previous, baseline=previous)], triggers=triggers)
    )
    assert threshold_eval.suspects == ()


def test_a_suspect_observation_never_becomes_the_drop_baseline() -> None:
    first = fixtures.observation_snapshot(1, {"price": fixtures.money_value("100.00")})
    suspect = fixtures.observation_snapshot(2, {"price": fixtures.money_value("180.00")}, is_suspect=True)
    confirmed = fixtures.observation_snapshot(3, {"price": fixtures.money_value("105.00")})
    history = _history(1, confirmed, previous=suspect, baseline=first)

    evaluation = hits_model.evaluate_scan(
        _subject(
            [history],
            triggers=(watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("20")),),
        )
    )

    assert evaluation.suspects == ()
    assert evaluation.hits == ()


def test_an_observation_matching_its_suspect_predecessor_is_no_longer_suspect() -> None:
    previous = fixtures.observation_snapshot(1, {"price": fixtures.money_value("100.00")})
    suspect = fixtures.observation_snapshot(2, {"price": fixtures.money_value("180.00")}, is_suspect=True)
    repeated = fixtures.observation_snapshot(3, {"price": fixtures.money_value("180.00")})
    history = _history(1, repeated, previous=suspect, baseline=previous)

    evaluation = hits_model.evaluate_scan(
        _subject(
            [history],
            triggers=(watch_model.Trigger(type="below", attribute="price", value=decimal.Decimal("200")),),
        )
    )

    assert evaluation.suspects == ()
    assert len(evaluation.hits) == 1


def test_the_health_remainder_counts_criteria_the_source_cannot_supply() -> None:
    entities = [
        _history(1, fixtures.observation_snapshot(11, {"price": fixtures.money_value("70.00")})),
        _history(2, fixtures.observation_snapshot(12, {"price": fixtures.money_value("60.00")})),
    ]
    subject = _subject(
        entities,
        criteria=(
            watch_model.Criterion(attribute="price", operator="lte", value=decimal.Decimal("80")),
            watch_model.Criterion(attribute="category", operator="eq", value="CAFÉS"),
        ),
        triggers=(watch_model.Trigger(type="new"),),
        covered_attributes=frozenset({"price"}),
    )

    evaluation = hits_model.evaluate_scan(subject)

    assert evaluation.hits == ()
    assert evaluation.remainder == (hits_model.RemainderEntry(attribute="category", unmatched_entities=2),)
    assert evaluation.unmatched_criteria == 1

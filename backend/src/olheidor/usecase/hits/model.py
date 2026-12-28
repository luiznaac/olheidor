"""Hit evaluation domain models and pure evaluation rules."""

from __future__ import annotations

import dataclasses
import datetime
import decimal
from collections.abc import Mapping, Sequence

from olheidor.usecase.commons import exceptions
from olheidor.usecase.observation import model as observation_model
from olheidor.usecase.watch import model as watch_model

type ValueMap = Mapping[str, observation_model.TypedValue]
type ValueDict = dict[str, observation_model.TypedValue]

_ZERO = decimal.Decimal("0")
_HUNDRED = decimal.Decimal("100")
_SUSPECT_THRESHOLD = decimal.Decimal("0.60")
_PRICE = "price"
_LIST_PRICE = "list_price"
_UNIT = "unit"


@dataclasses.dataclass(frozen=True, slots=True)
class ObservationSnapshot:
    id: int
    observed_at: datetime.datetime
    is_suspect: bool
    values: ValueMap


@dataclasses.dataclass(frozen=True, slots=True)
class EntityHistory:
    entity_id: int
    source_entity_id: str
    url: str
    title: str
    current: ObservationSnapshot
    previous: ObservationSnapshot | None
    baseline: ObservationSnapshot | None


@dataclasses.dataclass(frozen=True, slots=True)
class ScanSubject:
    scan_id: int
    subscription_id: int
    watch_id: int
    source_slug: str
    criteria: tuple[watch_model.Criterion, ...]
    triggers: tuple[watch_model.Trigger, ...]
    covered_attributes: frozenset[str]
    entities: tuple[EntityHistory, ...]


@dataclasses.dataclass(frozen=True, slots=True)
class Drop:
    amount: decimal.Decimal
    percent: decimal.Decimal | None


@dataclasses.dataclass(frozen=True, slots=True)
class Hit:
    entity_id: int
    source_entity_id: str
    url: str
    title: str
    observation_id: int
    triggers: tuple[watch_model.Trigger, ...]
    values: ValueMap
    drop_amount: decimal.Decimal | None = None
    drop_percent: decimal.Decimal | None = None
    standing_discount_percent: decimal.Decimal | None = None


@dataclasses.dataclass(frozen=True, slots=True)
class SuspectObservation:
    observation_id: int
    entity_id: int
    source_entity_id: str
    deviation_percent: decimal.Decimal | None = None


@dataclasses.dataclass(frozen=True, slots=True)
class RemainderEntry:
    attribute: str
    unmatched_entities: int


@dataclasses.dataclass(frozen=True, slots=True)
class ScanEvaluation:
    scan_id: int
    subscription_id: int
    source_slug: str
    hits: tuple[Hit, ...]
    suspects: tuple[SuspectObservation, ...]
    remainder: tuple[RemainderEntry, ...]
    unmatched_criteria: int


def evaluate_scan(subject: ScanSubject) -> ScanEvaluation:
    """Evaluate one scan's observations against its watch revision.

    Suspect observations are reported in the evaluation and excluded from hits and from future baselines.

    Args:
        subject: The scan's watch revision, source coverage and per-entity observation history.

    Returns:
        The scan's hits, suspect observations, health remainder and unmatched criterion count.
    """
    hits: list[Hit] = []
    suspects: list[SuspectObservation] = []
    seen_entities: set[int] = set()
    unit_pinned = any(criterion.attribute == _UNIT for criterion in subject.criteria)
    for history in subject.entities:
        if history.entity_id in seen_entities:
            continue
        seen_entities.add(history.entity_id)
        deviation = _deviation_percent(history.current.values, history.previous)
        if deviation is not None and deviation > _SUSPECT_THRESHOLD * _HUNDRED:
            reported_deviation: decimal.Decimal | None = None
            if deviation.is_finite():
                reported_deviation = deviation.quantize(decimal.Decimal("0.01"), rounding=decimal.ROUND_HALF_UP)
            suspects.append(
                SuspectObservation(
                    observation_id=history.current.id,
                    entity_id=history.entity_id,
                    source_entity_id=history.source_entity_id,
                    deviation_percent=reported_deviation,
                )
            )
            continue
        if not criteria_match(history.current.values, subject.criteria, unit_pinned=unit_pinned):
            continue
        fired = tuple(
            trigger for trigger in subject.triggers if _trigger_fires(trigger, history, unit_pinned=unit_pinned)
        )
        if not fired:
            continue
        strongest = _strongest_drop(fired, history)
        has_new_trigger = any(trigger.type == "new" for trigger in fired)
        standing_discount = _standing_discount_percent(history) if has_new_trigger else None
        hits.append(
            Hit(
                entity_id=history.entity_id,
                source_entity_id=history.source_entity_id,
                url=history.url,
                title=history.title,
                observation_id=history.current.id,
                triggers=fired,
                values=history.current.values,
                drop_amount=None if strongest is None else strongest.amount,
                drop_percent=None if strongest is None else _rounded_percent(strongest.percent),
                standing_discount_percent=standing_discount,
            )
        )
    remainder, unmatched_criteria = _health_remainder(subject, len(seen_entities))
    return ScanEvaluation(
        scan_id=subject.scan_id,
        subscription_id=subject.subscription_id,
        source_slug=subject.source_slug,
        hits=tuple(hits),
        suspects=tuple(suspects),
        remainder=remainder,
        unmatched_criteria=unmatched_criteria,
    )


def _health_remainder(
    subject: ScanSubject,
    entity_count: int,
) -> tuple[tuple[RemainderEntry, ...], int]:
    missing = dict.fromkeys(
        criterion.attribute for criterion in subject.criteria if criterion.attribute not in subject.covered_attributes
    )
    entries = tuple(RemainderEntry(attribute=attribute, unmatched_entities=entity_count) for attribute in missing)
    unmatched_criteria = sum(1 for criterion in subject.criteria if criterion.attribute in missing)
    return entries, unmatched_criteria


def _deviation_percent(
    current: ValueMap,
    previous: ObservationSnapshot | None,
) -> decimal.Decimal | None:
    if previous is None:
        return None
    if not _same_unit(current, previous.values):
        return None
    maximum: decimal.Decimal | None = None
    for attribute, current_typed in current.items():
        previous_typed = previous.values.get(attribute)
        if previous_typed is None:
            continue
        current_value = _typed_number(current_typed)
        previous_value = _typed_number(previous_typed)
        if current_value is None or previous_value is None:
            continue
        if previous_value == _ZERO:
            if current_value != _ZERO:
                return decimal.Decimal("Infinity")
            continue
        deviation = abs(current_value - previous_value) / abs(previous_value) * _HUNDRED
        if maximum is None or deviation > maximum:
            maximum = deviation
    return maximum


def criteria_match(
    values: ValueMap,
    criteria: Sequence[watch_model.Criterion],
    *,
    unit_pinned: bool = False,
) -> bool:
    """Return True when every criterion matches the entity's values (criteria combine by AND)."""
    return all(_criterion_matches(values, criterion, unit_pinned=unit_pinned) for criterion in criteria)


def _criterion_matches(
    values: ValueMap,
    criterion: watch_model.Criterion,
    *,
    unit_pinned: bool,
) -> bool:
    typed = values.get(criterion.attribute)
    if typed is None:
        return False
    actual = _typed_scalar(typed)
    if (
        criterion.attribute != _UNIT
        and not isinstance(actual, str)
        and _unit_marker(values) is not None
        and not unit_pinned
    ):
        return False
    expected = criterion.value
    operator = criterion.operator
    if operator == "eq":
        return actual == expected
    if operator == "ne":
        return actual != expected
    if isinstance(actual, str) or isinstance(expected, str):
        return False
    if operator == "lt":
        return actual < expected
    if operator == "lte":
        return actual <= expected
    if operator == "gt":
        return actual > expected
    if operator == "gte":
        return actual >= expected
    return False


def _trigger_fires(trigger: watch_model.Trigger, history: EntityHistory, *, unit_pinned: bool) -> bool:
    if trigger.type == "new":
        return history.previous is None
    if trigger.type == "drop":
        return _drop_fires(trigger, history)
    if trigger.type == "below":
        return _below_fires(trigger, history, unit_pinned=unit_pinned)
    return False


def _below_fires(trigger: watch_model.Trigger, history: EntityHistory, *, unit_pinned: bool) -> bool:
    if trigger.attribute is None or trigger.value is None:
        return False
    if _unit_marker(history.current.values) is not None and not unit_pinned:
        return False
    current = _value_number(history.current.values, trigger.attribute)
    threshold = _as_number(trigger.value)
    return current is not None and threshold is not None and current < threshold


def _drop_fires(trigger: watch_model.Trigger, history: EntityHistory) -> bool:
    attribute = trigger.attribute
    if attribute is None:
        return False
    drop = _drop_values(attribute, history)
    if drop is None:
        return False
    if trigger.percent is not None:
        return drop.percent is not None and drop.percent >= trigger.percent
    if trigger.value is not None:
        threshold = _as_number(trigger.value)
        return threshold is not None and drop.amount >= threshold
    return False


def _drop_values(attribute: str, history: EntityHistory) -> Drop | None:
    current_value = _value_number(history.current.values, attribute)
    if current_value is None:
        return None
    baseline = history.baseline
    if baseline is not None and not _same_unit(history.current.values, baseline.values):
        return None
    previous_value = None if baseline is None else _value_number(baseline.values, attribute)
    fall = _ZERO if previous_value is None else previous_value - current_value
    gap_previous = _ZERO
    if baseline is not None and attribute == _PRICE:
        gap_previous = _declared_gap(baseline.values)
    gap_current = _declared_gap(history.current.values) if attribute == _PRICE else _ZERO
    amount = max(_ZERO, fall, gap_current - gap_previous)

    reference: decimal.Decimal | None = None
    if previous_value is not None and previous_value > _ZERO:
        reference = previous_value
    if reference is None and attribute == _PRICE:
        list_price = _value_number(history.current.values, _LIST_PRICE)
        if list_price is not None and list_price > _ZERO:
            reference = list_price
    if reference is None and current_value > _ZERO:
        reference = current_value
    return Drop(amount=amount, percent=_percent(amount, reference))


def _standing_discount_percent(history: EntityHistory) -> decimal.Decimal | None:
    if history.previous is not None:
        return None
    gap = _declared_gap(history.current.values)
    if gap <= _ZERO:
        return None
    list_price = _value_number(history.current.values, _LIST_PRICE)
    return _rounded_percent(_percent(gap, list_price))


def _percent(amount: decimal.Decimal, reference: decimal.Decimal | None) -> decimal.Decimal | None:
    if reference is None or reference <= _ZERO:
        return None
    return amount / reference * _HUNDRED


def _rounded_percent(percent: decimal.Decimal | None) -> decimal.Decimal | None:
    if percent is None:
        return None
    return percent.quantize(decimal.Decimal("0.01"), rounding=decimal.ROUND_HALF_UP)


def _declared_gap(values: ValueMap) -> decimal.Decimal:
    price = _value_number(values, _PRICE)
    list_price = _value_number(values, _LIST_PRICE)
    if price is None or list_price is None:
        return _ZERO
    return max(_ZERO, list_price - price)


def _strongest_drop(
    triggers: Sequence[watch_model.Trigger],
    history: EntityHistory,
) -> Drop | None:
    best: Drop | None = None
    for trigger in triggers:
        if trigger.type != "drop" or trigger.attribute is None:
            continue
        drop = _drop_values(trigger.attribute, history)
        if drop is None:
            continue
        if best is None or drop.amount > best.amount:
            best = drop
    return best


def _same_unit(left: ValueMap, right: ValueMap) -> bool:
    left_unit = _unit_marker(left)
    right_unit = _unit_marker(right)
    if left_unit is None and right_unit is None:
        return True
    return left_unit is not None and left_unit == right_unit


def _unit_marker(values: ValueMap) -> str | None:
    typed = values.get(_UNIT)
    if typed is None:
        return None
    return typed.enum


def _value_number(
    values: ValueMap,
    attribute: str,
) -> decimal.Decimal | None:
    typed = values.get(attribute)
    if typed is None:
        return None
    return _typed_number(typed)


def _typed_number(typed: observation_model.TypedValue) -> decimal.Decimal | None:
    value = _typed_scalar(typed)
    return _as_number(value)


def _as_number(value: watch_model.ScalarValue) -> decimal.Decimal | None:
    if isinstance(value, str):
        return None
    if isinstance(value, decimal.Decimal):
        return value
    return decimal.Decimal(value)


def _typed_scalar(value: observation_model.TypedValue) -> watch_model.ScalarValue:
    if value.money is not None:
        return value.money
    if value.area is not None:
        return value.area
    if value.integer is not None:
        return value.integer
    if value.text is not None:
        return value.text
    if value.enum is not None:
        return value.enum
    raise exceptions.DataIntegrityError("observation value carries no typed column")

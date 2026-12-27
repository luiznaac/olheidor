"""Validation and normalization of a watch definition against the attribute catalog."""

from __future__ import annotations

import decimal
from collections.abc import Sequence

from olheidor.usecase.commons.exceptions import InvalidArgumentError
from olheidor.usecase.watch import model

_MAX_NAME_LENGTH = 255
_MAX_CONCERN_LENGTH = 64


def normalize_definition(
    definition: model.WatchDefinition,
    *,
    sources: Sequence[model.Source],
    attributes: Sequence[model.Attribute],
) -> model.WatchDefinition:
    """Validate a watch definition and return its canonical form.

    Raises:
        InvalidArgumentError: when a name, source, criterion or trigger is malformed.
    """
    sources_by_slug = {source.slug: source for source in sources}
    attributes_by_code = {attribute.code: attribute for attribute in attributes}
    return model.WatchDefinition(
        name=_normalize_label(definition.name, field="name", max_length=_MAX_NAME_LENGTH),
        concern=_normalize_label(definition.concern, field="concern", max_length=_MAX_CONCERN_LENGTH),
        criteria=tuple(_normalize_criterion(criterion, attributes_by_code) for criterion in definition.criteria),
        triggers=tuple(_normalize_trigger(trigger, attributes_by_code) for trigger in definition.triggers),
        sources=_normalize_sources(definition.sources, sources_by_slug),
    )


def _normalize_label(value: str, *, field: str, max_length: int) -> str:
    stripped = value.strip()
    if not stripped:
        raise InvalidArgumentError(f"{field} is required")
    if len(stripped) > max_length:
        raise InvalidArgumentError(f"{field} must be at most {max_length} characters")
    return stripped


def _normalize_sources(slugs: Sequence[str], sources_by_slug: dict[str, model.Source]) -> tuple[str, ...]:
    normalized: list[str] = []
    seen: set[str] = set()
    for slug in slugs:
        if slug not in sources_by_slug:
            raise InvalidArgumentError(f"unknown source: {slug}")
        if slug in seen:
            raise InvalidArgumentError(f"duplicate source: {slug}")
        seen.add(slug)
        normalized.append(slug)
    return tuple(normalized)


def _normalize_criterion(
    criterion: model.Criterion,
    attributes_by_code: dict[str, model.Attribute],
) -> model.Criterion:
    attribute = attributes_by_code.get(criterion.attribute)
    if attribute is None:
        raise InvalidArgumentError(f"unknown attribute: {criterion.attribute}")
    operator = criterion.operator
    if operator not in model.OPERATORS:
        raise InvalidArgumentError(f"unknown criterion operator: {operator}")
    if operator in model.ORDERED_OPERATORS and attribute.value_type not in model.NUMERIC_VALUE_TYPES:
        raise InvalidArgumentError(f"operator {operator} needs a numeric attribute, got {attribute.value_type}")
    return model.Criterion(
        attribute=attribute.code,
        operator=operator,
        value=_coerce_value(attribute, criterion.value),
    )


def _normalize_trigger(
    trigger: model.Trigger,
    attributes_by_code: dict[str, model.Attribute],
) -> model.Trigger:
    trigger_type = trigger.type
    if trigger_type not in model.TRIGGER_TYPES:
        raise InvalidArgumentError(f"unknown trigger type: {trigger_type}")
    if trigger_type == "new":
        if trigger.attribute is not None or trigger.percent is not None or trigger.value is not None:
            raise InvalidArgumentError("new trigger carries no attribute or threshold")
        return model.Trigger(type="new")

    attribute = _require_numeric_attribute(trigger.attribute, attributes_by_code)
    if trigger_type == "below":
        if trigger.percent is not None:
            raise InvalidArgumentError("below trigger carries an absolute value, not a percent threshold")
        below_value = trigger.value
        if below_value is None:
            raise InvalidArgumentError("below trigger needs a value")
        return model.Trigger(type="below", attribute=attribute.code, value=_coerce_value(attribute, below_value))

    return _normalize_drop_trigger(trigger, attribute)


def _normalize_drop_trigger(trigger: model.Trigger, attribute: model.Attribute) -> model.Trigger:
    has_percent = trigger.percent is not None
    has_value = trigger.value is not None
    if has_percent == has_value:
        raise InvalidArgumentError("drop trigger needs exactly one of percent or value")
    if trigger.percent is not None:
        return model.Trigger(
            type="drop",
            attribute=attribute.code,
            percent=_coerce_positive_percent(trigger.percent),
        )
    raw_value = trigger.value
    if raw_value is None:
        raise InvalidArgumentError("drop trigger needs exactly one of percent or value")
    value = _coerce_value(attribute, raw_value)
    if isinstance(value, str) or value <= 0:
        raise InvalidArgumentError("drop trigger threshold must be positive")
    return model.Trigger(type="drop", attribute=attribute.code, value=value)


def _require_numeric_attribute(
    code: str | None,
    attributes_by_code: dict[str, model.Attribute],
) -> model.Attribute:
    if code is None:
        raise InvalidArgumentError("trigger needs an attribute")
    attribute = attributes_by_code.get(code)
    if attribute is None:
        raise InvalidArgumentError(f"unknown attribute: {code}")
    if attribute.value_type not in model.NUMERIC_VALUE_TYPES:
        raise InvalidArgumentError(f"trigger needs a numeric attribute, got {attribute.value_type}")
    return attribute


def _coerce_positive_percent(raw: model.ScalarValue) -> decimal.Decimal:
    value = _coerce_decimal(raw, field="percent")
    if value <= 0:
        raise InvalidArgumentError("percent threshold must be positive")
    return value


def _coerce_value(attribute: model.Attribute, raw: model.ScalarValue) -> model.ScalarValue:
    if attribute.value_type in {"money", "area"}:
        return _coerce_decimal(raw, field=attribute.code)
    if attribute.value_type == "integer":
        return _coerce_integer(raw, field=attribute.code)
    if attribute.value_type in {"text", "enum"}:
        if not isinstance(raw, str):
            raise InvalidArgumentError(f"{attribute.code} expects a {attribute.value_type} value")
        return raw
    raise InvalidArgumentError(f"unsupported attribute type: {attribute.value_type}")


def _coerce_decimal(raw: object, *, field: str) -> decimal.Decimal:
    if isinstance(raw, bool) or raw is None:
        raise InvalidArgumentError(f"{field} expects a numeric value")
    try:
        value = raw if isinstance(raw, decimal.Decimal) else decimal.Decimal(str(raw).strip())
    except (decimal.InvalidOperation, ValueError) as error:
        raise InvalidArgumentError(f"{field} expects a numeric value") from error
    if not value.is_finite():
        raise InvalidArgumentError(f"{field} expects a finite numeric value")
    return value


def _coerce_integer(raw: object, *, field: str) -> int:
    if isinstance(raw, bool) or raw is None:
        raise InvalidArgumentError(f"{field} expects an integer value")
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        if raw.is_integer():
            return int(raw)
        raise InvalidArgumentError(f"{field} expects an integer value")
    if isinstance(raw, str):
        try:
            return int(raw.strip())
        except ValueError as error:
            raise InvalidArgumentError(f"{field} expects an integer value") from error
    raise InvalidArgumentError(f"{field} expects an integer value")

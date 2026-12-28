"""Briefing composition rules: groups, hit ordering, sentence, health footer and parts."""

from __future__ import annotations

import dataclasses
import datetime
import decimal
import itertools
import uuid
from collections.abc import Mapping, Sequence

from olheidor.usecase.hits import model as hits_model
from olheidor.usecase.observation import model as observation_model
from olheidor.usecase.sweep import model as sweep_model
from olheidor.usecase.watch import model as watch_model

PART_CHAR_LIMIT = 1900

_REQUEST_ID_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://olheidor.local/briefing")
_ZERO = decimal.Decimal("0")
_ONE = decimal.Decimal("1")
_TWO = decimal.Decimal("2")
_NEW = "new"
_DROP = "drop"
_BELOW = "below"
_PRICE = "price"
_AREA = "area"


@dataclasses.dataclass(frozen=True, slots=True)
class SourceScanReport:
    source_slug: str
    source_name: str
    status: sweep_model.ScanStatus
    error_message: str | None
    evaluation: hits_model.ScanEvaluation | None


@dataclasses.dataclass(frozen=True, slots=True)
class WatchScanReport:
    watch_id: int
    watch_name: str
    scan_time: datetime.datetime
    sources: tuple[SourceScanReport, ...]


@dataclasses.dataclass(frozen=True, slots=True)
class BriefingGroup:
    source_slug: str
    source_name: str
    hits: tuple[hits_model.Hit, ...]


@dataclasses.dataclass(frozen=True, slots=True)
class HealthIssue:
    source_slug: str
    source_name: str
    text: str


@dataclasses.dataclass(frozen=True, slots=True)
class Briefing:
    watch_id: int
    watch_name: str
    scan_time: datetime.datetime
    sentence: str
    groups: tuple[BriefingGroup, ...]
    health: tuple[HealthIssue, ...]
    parts: tuple[str, ...]
    request_id: str

    @property
    def text(self) -> str:
        return "\n\n".join(self.parts)

    @property
    def hit_count(self) -> int:
        return sum(len(group.hits) for group in self.groups)


def compose_briefing(report: WatchScanReport) -> Briefing | None:
    """Compose one watch scan into a briefing, or no briefing when no hits fired.

    Args:
        report: The watch's name, scan time and per-source scan outcomes from one sweep tick.

    Returns:
        The composed briefing with numbered parts, or None when the scan produced zero hits.
    """
    groups, health = _collect_groups_and_health(report.sources)
    total_hits = sum(len(group.hits) for group in groups)
    if total_hits == 0:
        return None
    sentence = _sentence(groups)
    header = f"{report.watch_name} — {_format_scan_time(report.scan_time)}\n{sentence}"
    blocks = [header, *(_render_group(group) for group in groups)]
    parts = _render_parts(blocks, _render_footer(health))
    return Briefing(
        watch_id=report.watch_id,
        watch_name=report.watch_name,
        scan_time=report.scan_time,
        sentence=sentence,
        groups=groups,
        health=health,
        parts=parts,
        request_id=briefing_request_id(report.watch_id, report.scan_time),
    )


def as_utc(instant: datetime.datetime) -> datetime.datetime:
    """Treat a naive instant as UTC and convert an aware one to UTC."""
    if instant.tzinfo is None:
        return instant.replace(tzinfo=datetime.UTC)
    return instant.astimezone(datetime.UTC)


def briefing_request_id(watch_id: int, scan_time: datetime.datetime) -> str:
    """Derive the stable X-Request-ID for one watch's briefing at one scan time."""
    utc = as_utc(scan_time)
    return str(uuid.uuid5(_REQUEST_ID_NAMESPACE, f"olheidor-briefing:{watch_id}:{utc.isoformat()}"))


def briefing_payload(briefing: Briefing) -> dict[str, object]:
    """Build the JSON payload Hermes receives for one briefing."""
    return {
        "watch": briefing.watch_name,
        "watch_id": briefing.watch_id,
        "scan_time": _iso_utc(briefing.scan_time),
        "sentence": briefing.sentence,
        "groups": [
            {
                "source": group.source_name,
                "source_slug": group.source_slug,
                "count": len(group.hits),
                "hits": [_hit_payload(hit) for hit in group.hits],
            }
            for group in briefing.groups
        ],
        "health": [issue.text for issue in briefing.health],
        "parts": list(briefing.parts),
        "text": briefing.text,
    }


def _collect_groups_and_health(
    sources: Sequence[SourceScanReport],
) -> tuple[tuple[BriefingGroup, ...], tuple[HealthIssue, ...]]:
    groups: list[BriefingGroup] = []
    health: list[HealthIssue] = []
    for source in sources:
        if source.status is sweep_model.ScanStatus.FAILURE:
            health.append(
                HealthIssue(
                    source_slug=source.source_slug,
                    source_name=source.source_name,
                    text=_failed_text(source),
                )
            )
            continue
        evaluation = source.evaluation
        hits = () if evaluation is None else tuple(_sorted_hits(evaluation.hits))
        groups.append(
            BriefingGroup(
                source_slug=source.source_slug,
                source_name=source.source_name,
                hits=hits,
            )
        )
        if evaluation is None:
            continue
        for entry in evaluation.remainder:
            health.append(
                HealthIssue(
                    source_slug=source.source_slug,
                    source_name=source.source_name,
                    text=_unmatched_text(source.source_name, entry),
                )
            )
    return tuple(groups), tuple(health)


def _failed_text(source: SourceScanReport) -> str:
    detail = "" if source.error_message is None else source.error_message.strip()
    if detail:
        return f"{source.source_name} failed: {detail}"
    return f"{source.source_name} failed"


def _unmatched_text(source_name: str, entry: hits_model.RemainderEntry) -> str:
    unit = "entity" if entry.unmatched_entities == 1 else "entities"
    return f"{source_name} could not match {entry.attribute} for {entry.unmatched_entities} {unit}"


def _sorted_hits(hits: Sequence[hits_model.Hit]) -> list[hits_model.Hit]:
    return sorted(hits, key=_hit_sort_key)


def _hit_sort_key(hit: hits_model.Hit) -> tuple[int, decimal.Decimal, decimal.Decimal, str, int]:
    title = hit.title.casefold()
    if hit.drop_amount is not None or hit.standing_discount_percent is not None:
        amount = hit.drop_amount if hit.drop_amount is not None else _standing_discount_gap(hit)
        percent = hit.drop_percent
        if percent is None:
            percent = hit.standing_discount_percent
        return (0, -amount, -(_ZERO if percent is None else percent), title, hit.entity_id)
    has_new = any(trigger.type == _NEW for trigger in hit.triggers)
    rank = _ONE if has_new else _TWO
    return (1, _ZERO, rank, title, hit.entity_id)


def _standing_discount_gap(hit: hits_model.Hit) -> decimal.Decimal:
    price = _typed_number(hit.values.get(_PRICE))
    list_price = _typed_number(hit.values.get("list_price"))
    if price is None or list_price is None:
        return _ZERO
    return max(_ZERO, list_price - price)


def _sentence(groups: Sequence[BriefingGroup]) -> str:
    hits = list(itertools.chain.from_iterable(group.hits for group in groups))
    total = len(hits)
    sources_with_hits = sum(1 for group in groups if group.hits)
    drops = 0
    new_listings = 0
    below = 0
    other = 0
    for hit in hits:
        trigger_types = {trigger.type for trigger in hit.triggers}
        if _DROP in trigger_types:
            drops += 1
        elif _NEW in trigger_types:
            new_listings += 1
        elif _BELOW in trigger_types:
            below += 1
        else:
            other += 1
    segments: list[str] = []
    if drops:
        segments.append(f"{drops} {_plural(drops, 'drop')}")
    if new_listings:
        segments.append(f"{new_listings} {_plural(new_listings, 'new listing')}")
    if below:
        segments.append(f"{below} below-threshold {_plural(below, 'hit')}")
    if other:
        segments.append(f"{other} {_plural(other, 'hit')}")
    headline = f"{total} {_plural(total, 'hit')} across {sources_with_hits} {_plural(sources_with_hits, 'source')}"
    if not segments:
        return f"{headline}."
    return f"{headline}: {', '.join(segments)}."


def _plural(count: int, singular: str) -> str:
    return singular if count == 1 else f"{singular}s"


def _render_group(group: BriefingGroup) -> str:
    lines = [f"{group.source_name} · {len(group.hits)}"]
    lines.extend(_render_hit(hit) for hit in group.hits)
    return "\n".join(lines)


def _render_hit(hit: hits_model.Hit) -> str:
    labels: list[str] = []
    price = _typed_number(hit.values.get(_PRICE))
    if price is not None:
        labels.append(_format_money(price))
    area = _typed_number(hit.values.get(_AREA))
    if area is not None:
        labels.append(_format_area(area))
    trigger_types = {trigger.type for trigger in hit.triggers}
    if _NEW in trigger_types:
        labels.append(_NEW)
    if hit.standing_discount_percent is not None:
        labels.append(f"{_format_decimal(hit.standing_discount_percent)}% off list")
    elif hit.drop_amount is not None:
        if hit.drop_percent is not None:
            labels.append(f"{_DROP} {_format_decimal(hit.drop_percent)}%")
        else:
            labels.append(f"{_DROP} {_format_money(hit.drop_amount)}")
    for trigger in hit.triggers:
        if trigger.type == _BELOW:
            labels.append(_below_label(trigger, hit.values))
    headline = f"[{hit.title}]({hit.url})"
    return "• " + " · ".join([headline, *labels])


def _below_label(
    trigger: watch_model.Trigger,
    values: Mapping[str, observation_model.TypedValue],
) -> str:
    attribute = "" if trigger.attribute is None else trigger.attribute
    typed = values.get(attribute)
    formatted = _format_trigger_value(trigger.value, typed, attribute)
    if not attribute or attribute == _PRICE:
        return f"{_BELOW} {formatted}"
    return f"{attribute} {_BELOW} {formatted}"


def _format_trigger_value(
    value: watch_model.ScalarValue | None,
    typed: observation_model.TypedValue | None,
    attribute: str,
) -> str:
    if value is None:
        return ""
    if typed is not None and typed.money is not None:
        return _format_money(_as_decimal(value))
    if typed is not None and typed.area is not None:
        return _format_area(_as_decimal(value))
    if attribute == _PRICE:
        return _format_money(_as_decimal(value))
    return _format_scalar(value)


def _as_decimal(value: watch_model.ScalarValue) -> decimal.Decimal:
    if isinstance(value, decimal.Decimal):
        return value
    return decimal.Decimal(str(value))


def _format_scalar(value: watch_model.ScalarValue) -> str:
    if isinstance(value, decimal.Decimal):
        return _format_decimal(value)
    return str(value)


def _format_decimal(value: decimal.Decimal) -> str:
    text = format(value.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _format_money(amount: decimal.Decimal) -> str:
    quantized = abs(amount).quantize(decimal.Decimal("0.01"), rounding=decimal.ROUND_HALF_UP)
    whole, cents = f"{quantized:.2f}".split(".")
    groups = f"{int(whole):,}".replace(",", ".")
    sign = "-" if amount < _ZERO else ""
    return f"{sign}R$ {groups},{cents}"


def _format_area(area: decimal.Decimal) -> str:
    return f"{_format_decimal(area)} m²"


def _typed_number(typed: observation_model.TypedValue | None) -> decimal.Decimal | None:
    if typed is None:
        return None
    if typed.money is not None:
        return typed.money
    if typed.area is not None:
        return typed.area
    return None


def _hit_payload(hit: hits_model.Hit) -> dict[str, object]:
    return {
        "title": hit.title,
        "url": hit.url,
        "entity_id": hit.entity_id,
        "source_entity_id": hit.source_entity_id,
        "price": _decimal_text(_typed_number(hit.values.get(_PRICE))),
        "triggers": [trigger.type for trigger in hit.triggers],
        "drop_amount": _decimal_text(hit.drop_amount),
        "drop_percent": _decimal_text(hit.drop_percent),
        "standing_discount_percent": _decimal_text(hit.standing_discount_percent),
        "line": _render_hit(hit),
    }


def _decimal_text(value: decimal.Decimal | None) -> str | None:
    if value is None:
        return None
    return _format_decimal(value)


def _render_footer(health: Sequence[HealthIssue]) -> str | None:
    if not health:
        return None
    return "\n".join(["Health", *(f"• {issue.text}" for issue in health)])


def _render_parts(blocks: Sequence[str], footer: str | None) -> tuple[str, ...]:
    parts = _pack_blocks(blocks, PART_CHAR_LIMIT)
    if footer is not None:
        if parts and len(parts[-1]) + 2 + len(footer) <= PART_CHAR_LIMIT:
            parts[-1] = f"{parts[-1]}\n\n{footer}"
        elif len(footer) <= PART_CHAR_LIMIT:
            parts.append(footer)
        else:
            parts.append(f"{footer[: PART_CHAR_LIMIT - 1]}…")
    if len(parts) > 1:
        total = len(parts)
        parts = [f"({index}/{total})\n{part}" for index, part in enumerate(parts, start=1)]
    return tuple(parts)


def _pack_blocks(blocks: Sequence[str], limit: int) -> list[str]:
    parts: list[str] = []
    current: list[str] = []
    current_length = 0

    def push(chunk: str, separator: str) -> None:
        nonlocal current_length
        addition = chunk if not current else separator + chunk
        if current and current_length + len(addition) > limit:
            parts.append("".join(current))
            current.clear()
            current.append(chunk)
            current_length = len(chunk)
            return
        current.append(addition)
        current_length += len(addition)

    for block in blocks:
        for index, line in enumerate(block.split("\n")):
            separator = "\n\n" if index == 0 else "\n"
            if len(line) <= limit:
                push(line, separator)
                continue
            for chunk_index in range(0, len(line), limit):
                chunk = line[chunk_index : chunk_index + limit]
                push(chunk, separator if chunk_index == 0 else "\n")
    if current:
        parts.append("".join(current))
    return parts


def _format_scan_time(instant: datetime.datetime) -> str:
    return as_utc(instant).strftime("%Y-%m-%d %H:%M:%S UTC")


def _iso_utc(instant: datetime.datetime) -> str:
    return as_utc(instant).isoformat().replace("+00:00", "Z")

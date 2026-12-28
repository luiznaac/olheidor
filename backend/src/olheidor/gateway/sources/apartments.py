"""Shared apartment-listing criteria and entity mapping for the two portals."""

from __future__ import annotations

import urllib.parse
from collections.abc import Sequence

from olheidor.gateway.sources import markup
from olheidor.usecase.hits import model as hits_model
from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model as observation_model
from olheidor.usecase.watch import model as watch_model

APARTMENT_ATTRIBUTES: tuple[observation_model.AttributeDefinition, ...] = (
    observation_model.AttributeDefinition("price", "Price", observation_model.ValueType.MONEY, "BRL"),
    observation_model.AttributeDefinition("area", "Private area", observation_model.ValueType.AREA, "m2"),
    observation_model.AttributeDefinition(
        "neighbourhood",
        "Neighbourhood",
        observation_model.ValueType.ENUM,
    ),
    observation_model.AttributeDefinition("rooms", "Rooms", observation_model.ValueType.INTEGER),
)

_NEIGHBOURHOOD = "neighbourhood"
_PRICE = "price"
_AREA = "area"
_ROOMS = "rooms"


def neighbourhood_value(criteria: watch_model.Criteria) -> str | None:
    """Return the watch's equality neighbourhood criterion value, if it names one."""
    for criterion in criteria:
        if (
            criterion.attribute == _NEIGHBOURHOOD
            and criterion.operator == "eq"
            and isinstance(criterion.value, str)
            and criterion.value.strip()
        ):
            return criterion.value.strip()
    return None


def room_count(
    criteria: watch_model.Criteria,
    *,
    operators: frozenset[str] = frozenset({"eq"}),
) -> int | None:
    """Return the watch's integer rooms criterion value when its operator is one of ``operators``."""
    for criterion in criteria:
        value = criterion.value
        if (
            criterion.attribute == _ROOMS
            and criterion.operator in operators
            and isinstance(value, int)
            and not isinstance(value, bool)
        ):
            return value
    return None


def default_neighbourhood(base_url: str) -> str:
    """Derive a displayable neighbourhood from the configured listing page URL."""
    path = markup.normalized_path(base_url)
    segment = path.rstrip("/").rsplit("/", 1)[-1]
    return segment.replace("-", " ").title() or "unknown"


def append_path_facet(base_url: str, segment: str) -> str:
    """Append one URL path segment to a portal's listing URL without duplicating it."""
    parts = urllib.parse.urlsplit(base_url)
    path = parts.path.rstrip("/")
    if segment and not path.endswith(f"/{segment}"):
        path = f"{path}/{segment}"
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path or "/", parts.query, parts.fragment))


def neighbourhood_url(base_url: str, neighbourhood: str | None) -> str:
    """Append the neighbourhood path facet to a portal's listing URL."""
    if not neighbourhood:
        return base_url.rstrip("/")
    return append_path_facet(base_url, markup.slugify(neighbourhood))


def entities_from_cards(
    cards: Sequence[markup.ListingCard],
    *,
    criteria: watch_model.Criteria,
    neighbourhood: str,
) -> tuple[observation_model.EntityObservation, ...]:
    """Map listing cards to entities, dropping development cards and non-matching listings."""
    entities: list[observation_model.EntityObservation] = []
    seen: set[str] = set()
    for card in cards:
        if card.key in seen:
            continue
        if markup.is_development_floor_price(card.full_text):
            continue
        entity = _entity(card, neighbourhood)
        if not hits_model.criteria_match(_value_map(entity), criteria):
            continue
        seen.add(card.key)
        entities.append(entity)
    return tuple(entities)


def _entity(card: markup.ListingCard, neighbourhood: str) -> observation_model.EntityObservation:
    price = markup.parse_money(card.current_text)
    area = markup.parse_area(card.current_text)
    if price is None or area is None:
        raise observation_adapter.SourceReadError(f"apartment listing at {card.url} has no price or private area")
    rooms = markup.parse_rooms(card.current_text)
    values = [
        observation_model.AttributeValue(_PRICE, observation_model.TypedValue(money=price)),
        observation_model.AttributeValue(_AREA, observation_model.TypedValue(area=area)),
        observation_model.AttributeValue(
            _NEIGHBOURHOOD,
            observation_model.TypedValue(enum=neighbourhood),
        ),
    ]
    if rooms is not None:
        values.append(
            observation_model.AttributeValue(
                _ROOMS,
                observation_model.TypedValue(integer=rooms),
            )
        )
    return observation_model.EntityObservation(
        source_entity_id=card.key,
        url=card.url,
        title=card.title or card.key,
        values=tuple(values),
    )


def _value_map(entity: observation_model.EntityObservation) -> dict[str, observation_model.TypedValue]:
    return {value.attribute_code: value.value for value in entity.values}

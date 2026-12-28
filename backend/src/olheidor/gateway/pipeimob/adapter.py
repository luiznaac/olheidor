"""UNA / PipeImob apartment-portal adapter: server-filtered query sweep."""

from __future__ import annotations

import decimal

import httpx

from olheidor.gateway.sources import apartments, pagination
from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model
from olheidor.usecase.watch import model as watch_model

_BROWSER_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_REQUEST_HEADERS = {"User-Agent": _BROWSER_USER_AGENT}


class PipeImobAdapter:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        source: model.SourceDescriptor,
        base_url: str,
    ) -> None:
        self._client = client
        self._source = source
        self._base_url = base_url.rstrip("/")

    @property
    def descriptor(self) -> model.SourceDescriptor:
        return self._source

    @property
    def attributes(self) -> tuple[model.AttributeDefinition, ...]:
        return apartments.APARTMENT_ATTRIBUTES

    @property
    def read_path(self) -> str:
        return "/venda/todos/curitiba/<bairro> → ?pagina=N"

    async def read(self, criteria: watch_model.Criteria = ()) -> model.SourceSnapshot:
        """Read the filtered, paged UNA result grid and drop development floor-price cards.

        Sends a browser user agent because the portal's WAF rejects the shared client's default one.

        Args:
            criteria: The watch criteria mapped onto the portal's query filters and neighbourhood facet.

        Returns:
            The listing entities with price, private area and neighbourhood plus the heading's total.

        Raises:
            SourceReadError: If a page cannot be read, no page declares a total, or a repeated page never ends.
        """
        criterion_neighbourhood = apartments.neighbourhood_value(criteria)
        url = apartments.neighbourhood_url(self._base_url, criterion_neighbourhood)
        try:
            walk = await pagination.read_listing_pages(
                self._client,
                url=url,
                params=_filter_params(criteria),
                page_param="pagina",
                headers=_REQUEST_HEADERS,
            )
        except httpx.HTTPError as error:
            msg = f"pipeimob read failed for {self._source.slug}: {error}"
            raise observation_adapter.SourceReadError(msg) from error
        neighbourhood = (
            criterion_neighbourhood or walk.neighbourhood or apartments.default_neighbourhood(self._base_url)
        )
        return model.SourceSnapshot(
            entities=apartments.entities_from_cards(
                walk.cards,
                criteria=criteria,
                neighbourhood=neighbourhood,
            ),
            declared_total=walk.declared_total,
        )


def _filter_params(criteria: watch_model.Criteria) -> dict[str, str]:
    bounds: dict[str, decimal.Decimal] = {}
    for criterion in criteria:
        value = criterion.value
        if criterion.attribute == "price":
            _apply_range(bounds, "precoMin", "precoMax", criterion.operator, value)
        elif criterion.attribute == "area":
            _apply_range(bounds, "areaMin", "areaMax", criterion.operator, value)
    params = {key: _format_decimal(value) for key, value in bounds.items()}
    rooms = apartments.room_count(criteria, operators=frozenset({"eq", "gte", "gt"}))
    if rooms is not None:
        params["quartos"] = str(rooms)
    return params


def _apply_range(
    bounds: dict[str, decimal.Decimal],
    min_key: str,
    max_key: str,
    operator: str,
    raw_value: object,
) -> None:
    value = _as_decimal(raw_value)
    if value is None:
        return
    if operator in {"gte", "gt"}:
        current = bounds.get(min_key)
        bounds[min_key] = value if current is None else max(current, value)
    elif operator in {"lte", "lt"}:
        current = bounds.get(max_key)
        bounds[max_key] = value if current is None else min(current, value)
    elif operator == "eq":
        bounds[min_key] = value
        bounds[max_key] = value


def _as_decimal(value: object) -> decimal.Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, decimal.Decimal):
        return value
    if isinstance(value, int):
        return decimal.Decimal(value)
    try:
        return decimal.Decimal(str(value).strip())
    except decimal.InvalidOperation:
        return None


def _format_decimal(value: decimal.Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"

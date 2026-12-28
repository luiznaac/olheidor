"""WooCommerce platform adapter: read the Store API products endpoint."""

from __future__ import annotations

import decimal
from typing import Any

import httpx

from olheidor.gateway.sources import attributes as source_attributes
from olheidor.gateway.sources import base as source_base
from olheidor.gateway.sources import reading
from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model
from olheidor.usecase.watch import model as watch_model

_PAGE_LIMIT = 100
_ATTRIBUTES = (
    source_attributes.PRICE,
    source_attributes.LIST_PRICE,
)


class WooCommerceAdapter(source_base.HttpSourceAdapter):
    _attributes = _ATTRIBUTES
    _read_path = "/wp-json/wc/store/v1/products"
    _platform = "woocommerce"

    async def read(self, criteria: watch_model.Criteria = ()) -> model.SourceSnapshot:
        """Read every page of the Store API product catalog.

        Args:
            criteria: Unused; the catalog is read in full and criteria gate hits later.

        Returns:
            One entity per product carrying price and declared list price.

        Raises:
            SourceReadError: If the catalog cannot be read or a product is malformed.
        """
        try:
            products, declared_total = await _products(self._client, self._base_url)
        except httpx.HTTPError as error:
            raise self._read_error(error) from error
        return model.SourceSnapshot(entities=_entities(products), declared_total=declared_total)


async def _products(client: httpx.AsyncClient, base_url: str) -> tuple[list[dict[str, Any]], int | None]:
    products: list[dict[str, Any]] = []
    declared_total: int | None = None
    page = 1
    while True:
        response = await client.get(
            f"{base_url}/wp-json/wc/store/v1/products",
            params={"per_page": _PAGE_LIMIT, "page": page},
        )
        response.raise_for_status()
        try:
            payload = response.json()
        except ValueError as error:
            raise observation_adapter.SourceReadError("woocommerce products response is not valid JSON") from error
        if not isinstance(payload, list):
            raise observation_adapter.SourceReadError("woocommerce products response is not a list")
        if not payload:
            break
        current_total = _header_int(response, "X-WP-Total")
        if current_total is not None:
            if declared_total is not None and declared_total != current_total:
                raise observation_adapter.SourceReadError("woocommerce X-WP-Total changed between pages")
            declared_total = current_total
        products.extend(payload)
        total_pages = _header_int(response, "X-WP-TotalPages")
        if total_pages is not None:
            if page >= total_pages:
                break
        elif len(payload) < _PAGE_LIMIT:
            break
        page += 1
    return products, declared_total


def _header_int(response: httpx.Response, name: str) -> int | None:
    raw = response.headers.get(name)
    if raw is None:
        return None
    try:
        value = int(raw)
    except ValueError as error:
        raise observation_adapter.SourceReadError(f"woocommerce header {name} is not an integer") from error
    if value < 0:
        raise observation_adapter.SourceReadError(f"woocommerce header {name} is negative")
    return value


def _entities(products: list[dict[str, Any]]) -> tuple[model.EntityObservation, ...]:
    entities: list[model.EntityObservation] = []
    seen_entity_ids: set[str] = set()
    for product in products:
        if not isinstance(product, dict) or product.get("id") is None:
            raise observation_adapter.SourceReadError("woocommerce product has no id")
        entity_id = str(product["id"])
        if entity_id in seen_entity_ids:
            continue
        seen_entity_ids.add(entity_id)
        title = product.get("name")
        if not isinstance(title, str) or not title.strip():
            raise observation_adapter.SourceReadError("woocommerce product has no name")
        url = product.get("permalink")
        if not isinstance(url, str) or not url:
            raise observation_adapter.SourceReadError("woocommerce product has no permalink")
        prices = product.get("prices")
        if not isinstance(prices, dict):
            raise observation_adapter.SourceReadError("woocommerce product has no prices")
        price = _money(prices, "price")
        values: list[model.AttributeValue] = [
            model.AttributeValue("price", model.TypedValue(money=price)),
        ]
        if product.get("on_sale") is True:
            regular_price = _money(prices, "regular_price")
            if regular_price > price:
                values.append(model.AttributeValue("list_price", model.TypedValue(money=regular_price)))
        entities.append(
            model.EntityObservation(
                source_entity_id=entity_id,
                url=url,
                title=title.strip(),
                values=tuple(values),
            )
        )
    return tuple(entities)


def _money(prices: dict[str, Any], key: str) -> decimal.Decimal:
    raw = prices.get(key)
    if raw is None or raw == "":
        raise observation_adapter.SourceReadError(f"woocommerce product prices.{key} is missing")
    minor_unit = prices.get("currency_minor_unit", 2)
    if not isinstance(minor_unit, int) or isinstance(minor_unit, bool) or minor_unit < 0:
        raise observation_adapter.SourceReadError("woocommerce currency_minor_unit is not a non-negative integer")
    currency = prices.get("currency_code")
    if currency != "BRL":
        raise observation_adapter.SourceReadError(f"woocommerce price currency {currency!r} is not BRL")
    try:
        amount = decimal.Decimal(str(raw).strip())
    except (decimal.InvalidOperation, ValueError) as error:
        raise observation_adapter.SourceReadError(f"invalid woocommerce money value: {raw!r}") from error
    return reading.money(amount / decimal.Decimal(10) ** minor_unit)

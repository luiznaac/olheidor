"""VTEX platform adapter: read one store's public catalog search."""

from __future__ import annotations

import asyncio
import decimal
import re
from typing import Any

import httpx

from olheidor.gateway.sources import attributes as source_attributes
from olheidor.gateway.sources import base as source_base
from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model
from olheidor.usecase.watch import model as watch_model

_SEARCH_PATH = "/api/catalog_system/pub/products/search"
_PAGE_SIZE = 50
_PAGE_CONCURRENCY = 8
_PAGE_ATTEMPTS = 3
_RETRY_BASE_DELAY_SECONDS = 0.25
_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
_RESOURCES_TOTAL = re.compile(r"^[^/]+/(\d+)$")

type JsonObject = dict[str, Any]

_ATTRIBUTES = (
    source_attributes.PRICE,
    source_attributes.LIST_PRICE,
    source_attributes.CATEGORY,
    model.AttributeDefinition(code="unit", label="Unit", value_type=model.ValueType.ENUM),
)


class VtexAdapter(source_base.HttpSourceAdapter):
    _attributes = _ATTRIBUTES
    _read_path = _SEARCH_PATH
    _platform = "vtex"

    async def read(self, criteria: watch_model.Criteria = ()) -> model.SourceSnapshot:
        """Read the store's catalog search with price, list price, category and unit.

        `price` is VTEX `Price`, expressed per `measurementUnit`; `FullSellingPrice` is never read because
        `unitMultiplier` expresses it in the selling unit instead. `list_price` is `ListPrice` (or
        `PriceWithoutDiscount` when `ListPrice` is zero/missing) whenever it is positive.

        Args:
            criteria: Unused; the catalog is read in full and criteria gate hits later.

        Returns:
            The item-keyed entity observations with the catalog's declared total.

        Raises:
            SourceReadError: If the catalog cannot be read or returns a payload the adapter cannot trust.
        """
        del criteria
        try:
            products, declared_total = await _catalog(self._client, self._base_url)
        except httpx.HTTPError as error:
            raise self._read_error(error) from error
        return model.SourceSnapshot(
            entities=_entities(products, self._base_url),
            declared_total=declared_total,
        )


async def _catalog(client: httpx.AsyncClient, base_url: str) -> tuple[list[JsonObject], int | None]:
    first_page, declared_total = await _search_page(client, base_url, 0)
    if declared_total is None:
        return await _walk_without_total(client, base_url, first_page)
    page_count = (declared_total + _PAGE_SIZE - 1) // _PAGE_SIZE
    pages = [first_page]
    if page_count > 1:
        semaphore = asyncio.Semaphore(_PAGE_CONCURRENCY)

        async def read_page(index: int) -> list[Any]:
            async with semaphore:
                page, page_total = await _search_page(client, base_url, index * _PAGE_SIZE)
            if page_total is not None and page_total != declared_total:
                raise observation_adapter.SourceReadError("vtex search resources total changed between pages")
            return page

        tasks = [asyncio.create_task(read_page(index)) for index in range(1, page_count)]
        try:
            later_pages = await asyncio.gather(*tasks)
        except BaseException:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
        pages.extend(later_pages)
    products: list[JsonObject] = []
    seen_product_ids: set[str] = set()
    for page in pages:
        new_products = _collect_products(page, products, seen_product_ids)
        if len(page) >= _PAGE_SIZE and new_products == 0:
            raise observation_adapter.SourceReadError("vtex search repeated a page without advancing")
    return products, declared_total


async def _walk_without_total(
    client: httpx.AsyncClient,
    base_url: str,
    first_page: list[Any],
) -> tuple[list[JsonObject], None]:
    products: list[JsonObject] = []
    seen_product_ids: set[str] = set()
    page = first_page
    start = 0
    while True:
        if not page:
            break
        new_products = _collect_products(page, products, seen_product_ids)
        start += len(page)
        if len(page) < _PAGE_SIZE:
            break
        if new_products == 0:
            raise observation_adapter.SourceReadError("vtex search repeated a page without advancing")
        page, _ = await _search_page(client, base_url, start)
    return products, None


def _collect_products(
    page: list[Any],
    products: list[JsonObject],
    seen_product_ids: set[str],
) -> int:
    new_products = 0
    for product in page:
        if not isinstance(product, dict):
            raise observation_adapter.SourceReadError("vtex search returned a product that is not an object")
        product_id = product.get("productId")
        if product_id is not None:
            key = str(product_id)
            if key in seen_product_ids:
                continue
            seen_product_ids.add(key)
        products.append(product)
        new_products += 1
    return new_products


async def _search_page(
    client: httpx.AsyncClient,
    base_url: str,
    start: int,
) -> tuple[list[Any], int | None]:
    response = await _search_response(client, base_url, start)
    try:
        payload = response.json()
    except ValueError as error:
        raise observation_adapter.SourceReadError("vtex search response is not valid JSON") from error
    if not isinstance(payload, list):
        raise observation_adapter.SourceReadError("vtex search response is not a list")
    return payload, _resources_total(response.headers.get("resources"))


async def _search_response(client: httpx.AsyncClient, base_url: str, start: int) -> httpx.Response:
    attempt = 0
    while True:
        response = await client.get(
            f"{base_url}{_SEARCH_PATH}",
            params={"_from": start, "_to": start + _PAGE_SIZE - 1},
        )
        if response.status_code in _RETRY_STATUSES and attempt < _PAGE_ATTEMPTS - 1:
            attempt += 1
            await asyncio.sleep(_RETRY_BASE_DELAY_SECONDS * attempt)
            continue
        response.raise_for_status()
        return response


def _resources_total(raw: str | None) -> int | None:
    if raw is None:
        return None
    match = _RESOURCES_TOTAL.fullmatch(raw.strip())
    if match is None:
        raise observation_adapter.SourceReadError(f"vtex search resources header {raw!r} is malformed")
    return int(match.group(1))


def _entities(products: list[JsonObject], base_url: str) -> tuple[model.EntityObservation, ...]:
    entities: list[model.EntityObservation] = []
    seen_item_ids: set[str] = set()
    for product in products:
        product_name = _product_name(product)
        url = _product_url(product, base_url)
        category = _category(product)
        items = product.get("items")
        if not isinstance(items, list):
            raise observation_adapter.SourceReadError("vtex product items is not a list")
        for item in items:
            if not isinstance(item, dict) or item.get("itemId") is None:
                raise observation_adapter.SourceReadError("vtex product returned an item without an id")
            item_id = str(item["itemId"])
            if item_id in seen_item_ids:
                continue
            seen_item_ids.add(item_id)
            offer = _offer(item)
            price = _money(offer.get("Price"), "price")
            list_price = _list_price(offer)
            values = [model.AttributeValue("price", model.TypedValue(money=price))]
            if list_price is not None:
                values.append(model.AttributeValue("list_price", model.TypedValue(money=list_price)))
            if category is not None:
                values.append(model.AttributeValue("category", model.TypedValue(enum=category)))
            values.append(model.AttributeValue("unit", model.TypedValue(enum=_unit(item))))
            entities.append(
                model.EntityObservation(
                    source_entity_id=item_id,
                    url=url,
                    title=_item_title(product_name, item),
                    values=tuple(values),
                )
            )
    return tuple(entities)


def _product_name(product: JsonObject) -> str:
    name = product.get("productName")
    if not isinstance(name, str) or not name.strip():
        raise observation_adapter.SourceReadError("vtex product has no productName")
    return name.strip()


def _product_url(product: JsonObject, base_url: str) -> str:
    link = product.get("link")
    if isinstance(link, str) and link:
        return link
    link_text = product.get("linkText")
    if isinstance(link_text, str) and link_text.strip("/"):
        return f"{base_url}/{link_text.strip('/')}/p"
    raise observation_adapter.SourceReadError("vtex product has no link or linkText")


def _category(product: JsonObject) -> str | None:
    categories = product.get("categories")
    if categories is None:
        return None
    if not isinstance(categories, list):
        raise observation_adapter.SourceReadError("vtex product categories is not a list")
    for raw in categories:
        if isinstance(raw, str):
            parts = [part.strip() for part in raw.strip("/").split("/") if part.strip()]
            if parts:
                return parts[-1]
    return None


def _offer(item: JsonObject) -> JsonObject:
    sellers = item.get("sellers")
    if not isinstance(sellers, list):
        raise observation_adapter.SourceReadError("vtex item sellers is not a list")
    chosen: JsonObject | None = None
    for seller in sellers:
        if not isinstance(seller, dict):
            continue
        if chosen is None:
            chosen = seller
        if seller.get("sellerDefault") is True:
            chosen = seller
            break
    if chosen is None:
        raise observation_adapter.SourceReadError("vtex item has no seller")
    offer = chosen.get("commertialOffer")
    if not isinstance(offer, dict):
        raise observation_adapter.SourceReadError("vtex item seller has no commertialOffer")
    return offer


def _money(raw: Any, field: str) -> decimal.Decimal:
    if raw is None or isinstance(raw, bool) or not isinstance(raw, int | float | str | decimal.Decimal):
        raise observation_adapter.SourceReadError(f"vtex item offer has no numeric {field}")
    try:
        amount = decimal.Decimal(str(raw))
    except decimal.InvalidOperation as error:
        raise observation_adapter.SourceReadError(f"vtex item offer {field} is not a number") from error
    if not amount.is_finite():
        raise observation_adapter.SourceReadError(f"vtex item offer {field} is not finite")
    return amount.quantize(decimal.Decimal("0.01"))


def _list_price(offer: JsonObject) -> decimal.Decimal | None:
    for field in ("ListPrice", "PriceWithoutDiscount"):
        raw = offer.get(field)
        if raw is None:
            continue
        candidate = _money(raw, field)
        if candidate > 0:
            return candidate
    return None


def _unit(item: JsonObject) -> str:
    unit = item.get("measurementUnit")
    if not isinstance(unit, str) or not unit.strip():
        raise observation_adapter.SourceReadError("vtex item has no measurementUnit")
    return unit.strip()


def _item_title(product_name: str, item: JsonObject) -> str:
    item_name = item.get("name")
    if isinstance(item_name, str) and item_name.strip() and item_name.strip() != product_name:
        return f"{product_name} — {item_name.strip()}"
    return product_name

"""VTEX platform adapter: read one store's public catalog search."""

from __future__ import annotations

import asyncio
import dataclasses
import decimal
import re
from collections.abc import Coroutine
from typing import Any

import httpx

from olheidor.gateway.sources import attributes as source_attributes
from olheidor.gateway.sources import base as source_base
from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model
from olheidor.usecase.watch import model as watch_model

_SEARCH_PATH = "/api/catalog_system/pub/products/search"
_CATEGORY_TREE_PATH = "/api/catalog_system/pub/category/tree/10"
_PAGE_SIZE = 50
_PAGE_CONCURRENCY = 8
_PAGE_ATTEMPTS = 3
_RETRY_BASE_DELAY_SECONDS = 0.25
_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
_MAX_SEARCH_RESULTS = 2500
_MAX_PAGE_COUNT = _MAX_SEARCH_RESULTS // _PAGE_SIZE
_RESOURCES_TOTAL = re.compile(r"^[^/]+/(\d+)$")

type JsonObject = dict[str, Any]
type JsonPage = list[Any]
type CatalogRead = tuple[list[JsonObject], int | None]
type PageRead = tuple[JsonPage, int | None]


@dataclasses.dataclass(frozen=True, slots=True)
class _CategoryNode:
    id: int
    name: str
    path: tuple[int, ...]
    children: tuple[_CategoryNode, ...]


@dataclasses.dataclass(frozen=True, slots=True)
class _Partition:
    fq: str | None
    first_page: JsonPage
    declared_total: int | None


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
            criteria: A single `category eq` criterion narrows the read to that category's query path;
                otherwise the catalog is read in full (split by category above the search result cap) and
                criteria gate hits later.

        Returns:
            The item-keyed entity observations with the catalog's declared total.

        Raises:
            SourceReadError: If the catalog cannot be read or returns a payload the adapter cannot trust.
        """
        try:
            products, declared_total = await _catalog(self._client, self._base_url, criteria)
        except httpx.HTTPError as error:
            raise self._read_error(error) from error
        return model.SourceSnapshot(
            entities=_entities(products, self._base_url),
            declared_total=declared_total,
        )


async def _catalog(
    client: httpx.AsyncClient,
    base_url: str,
    criteria: watch_model.Criteria,
) -> CatalogRead:
    category = _category_criterion(criteria)
    if category is not None:
        return await _category_catalog(client, base_url, category)
    return await _store_catalog(client, base_url)


def _category_criterion(criteria: watch_model.Criteria) -> str | None:
    values: list[str] = []
    for criterion in criteria:
        if criterion.attribute != "category" or criterion.operator != "eq":
            continue
        if not isinstance(criterion.value, str):
            continue
        value = criterion.value.strip()
        if value:
            values.append(value)
    return values[0] if len(values) == 1 else None


async def _category_catalog(
    client: httpx.AsyncClient,
    base_url: str,
    category: str,
) -> CatalogRead:
    tree = await _category_tree(client, base_url)
    roots = _nodes_named(tree, category)
    if not roots:
        # The category tree is the source's own catalog: no matching node means no matching products.
        return [], 0
    semaphore = asyncio.Semaphore(_PAGE_CONCURRENCY)
    raw_products, declared_total = await _read_subtrees(client, base_url, tuple(roots), semaphore)
    return _dedupe_products(raw_products), declared_total


async def _store_catalog(client: httpx.AsyncClient, base_url: str) -> CatalogRead:
    first_page, declared_total = await _search_page(client, base_url, 0)
    semaphore = asyncio.Semaphore(_PAGE_CONCURRENCY)
    if declared_total is None or declared_total <= _MAX_SEARCH_RESULTS:
        partition = _Partition(fq=None, first_page=first_page, declared_total=declared_total)
        return await _read_partition(client, base_url, partition, semaphore)
    tree = await _category_tree(client, base_url)
    if not tree:
        partition = _Partition(fq=None, first_page=first_page, declared_total=declared_total)
        return await _read_partition(client, base_url, partition, semaphore)
    raw_products, _ = await _read_subtrees(client, base_url, tree, semaphore)
    latest_total = await _probe_total(client, base_url)
    return _dedupe_products(raw_products), declared_total if latest_total is None else latest_total


async def _read_subtrees(
    client: httpx.AsyncClient,
    base_url: str,
    nodes: tuple[_CategoryNode, ...],
    semaphore: asyncio.Semaphore,
) -> CatalogRead:
    first_reads = await _gather_cancelling([_first_read(client, base_url, node, semaphore) for node in nodes])
    partitions: list[tuple[int, _Partition]] = []
    split_groups: list[tuple[int, tuple[_CategoryNode, ...]]] = []
    observed: list[int | None] = [total for _, total in first_reads]
    for index, (node, (first_page, total)) in enumerate(zip(nodes, first_reads, strict=True)):
        if total is not None and total > _MAX_SEARCH_RESULTS:
            if not node.children:
                raise observation_adapter.SourceReadError(
                    f"vtex category {node.name!r} has {total} products, over the {_MAX_SEARCH_RESULTS} result limit"
                )
            split_groups.append((index, node.children))
        else:
            partitions.append(
                (index, _Partition(fq=_category_filter(node.path), first_page=first_page, declared_total=total))
            )
    products: list[JsonObject] = []
    if partitions:
        partition_results = await _gather_cancelling(
            [_read_partition(client, base_url, partition, semaphore) for _, partition in partitions]
        )
        for (index, _), (partition_products, partition_total) in zip(partitions, partition_results, strict=True):
            observed[index] = partition_total if partition_total is not None else observed[index]
            products.extend(partition_products)
    for index, children in split_groups:
        child_products, child_total = await _read_subtrees(client, base_url, children, semaphore)
        products.extend(child_products)
        observed[index] = _max_total(observed[index], child_total)
    if any(total is None for total in observed):
        return products, None
    return products, sum(total for total in observed if total is not None)


async def _first_read(
    client: httpx.AsyncClient,
    base_url: str,
    node: _CategoryNode,
    semaphore: asyncio.Semaphore,
) -> PageRead:
    async with semaphore:
        return await _search_page(client, base_url, 0, fq=_category_filter(node.path))


async def _read_partition(
    client: httpx.AsyncClient,
    base_url: str,
    partition: _Partition,
    semaphore: asyncio.Semaphore,
) -> CatalogRead:
    if partition.declared_total is None:
        return await _read_unknown_partition(client, base_url, partition, semaphore)
    page_count = min((partition.declared_total + _PAGE_SIZE - 1) // _PAGE_SIZE, _MAX_PAGE_COUNT)
    pages = [partition.first_page]
    observed_total: int | None = partition.declared_total
    if page_count > 1:

        async def read_page(index: int) -> PageRead:
            async with semaphore:
                return await _search_page(client, base_url, index * _PAGE_SIZE, fq=partition.fq)

        fetched = await _gather_cancelling([read_page(index) for index in range(1, page_count)])
        for page, page_total in fetched:
            pages.append(page)
            if page_total is not None:
                observed_total = page_total
    products: list[JsonObject] = []
    seen_product_ids: set[str] = set()
    for page in pages:
        new_products = _collect_products(page, products, seen_product_ids)
        if len(page) >= _PAGE_SIZE and new_products == 0:
            raise observation_adapter.SourceReadError("vtex search repeated a page without advancing")
    return products, observed_total


async def _read_unknown_partition(
    client: httpx.AsyncClient,
    base_url: str,
    partition: _Partition,
    semaphore: asyncio.Semaphore,
) -> CatalogRead:
    products: list[JsonObject] = []
    seen_product_ids: set[str] = set()
    observed_total: int | None = None
    page = partition.first_page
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
        if start >= _MAX_SEARCH_RESULTS:
            break
        async with semaphore:
            page, page_total = await _search_page(client, base_url, start, fq=partition.fq)
        if page_total is not None:
            observed_total = page_total
    return products, observed_total


def _max_total(current: int | None, candidate: int | None) -> int | None:
    if candidate is None:
        return current
    if current is None:
        return candidate
    return max(current, candidate)


async def _gather_cancelling[ResultT](coroutines: list[Coroutine[Any, Any, ResultT]]) -> list[ResultT]:
    tasks = [asyncio.create_task(coroutine) for coroutine in coroutines]
    try:
        return list(await asyncio.gather(*tasks))
    except BaseException:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise


def _dedupe_products(products: list[JsonObject]) -> list[JsonObject]:
    deduped: list[JsonObject] = []
    seen_product_ids: set[str] = set()
    for product in products:
        product_id = product.get("productId")
        if product_id is not None:
            key = str(product_id)
            if key in seen_product_ids:
                continue
            seen_product_ids.add(key)
        deduped.append(product)
    return deduped


async def _category_tree(client: httpx.AsyncClient, base_url: str) -> tuple[_CategoryNode, ...]:
    response = await _get_response(client, f"{base_url}{_CATEGORY_TREE_PATH}")
    try:
        payload = response.json()
    except ValueError as error:
        raise observation_adapter.SourceReadError("vtex category tree response is not valid JSON") from error
    return _parse_category_nodes(payload, ())


def _parse_category_nodes(payload: Any, parent_path: tuple[int, ...]) -> tuple[_CategoryNode, ...]:
    if not isinstance(payload, list):
        raise observation_adapter.SourceReadError("vtex category tree response is not a list")
    nodes: list[_CategoryNode] = []
    for raw in payload:
        if not isinstance(raw, dict):
            raise observation_adapter.SourceReadError("vtex category tree returned a node that is not an object")
        raw_id = raw.get("id")
        if isinstance(raw_id, bool) or not isinstance(raw_id, int | str):
            raise observation_adapter.SourceReadError("vtex category tree node has no id")
        try:
            node_id = int(raw_id)
        except ValueError as error:
            raise observation_adapter.SourceReadError("vtex category tree node id is not an integer") from error
        name = raw.get("name")
        if not isinstance(name, str) or not name.strip():
            raise observation_adapter.SourceReadError("vtex category tree node has no name")
        path = (*parent_path, node_id)
        children = raw.get("children")
        nodes.append(
            _CategoryNode(
                id=node_id,
                name=name.strip(),
                path=path,
                children=() if children is None else _parse_category_nodes(children, path),
            )
        )
    return tuple(nodes)


def _nodes_named(nodes: tuple[_CategoryNode, ...], name: str) -> list[_CategoryNode]:
    matches: list[_CategoryNode] = []
    for node in nodes:
        if node.name == name:
            matches.append(node)
        matches.extend(_nodes_named(node.children, name))
    return matches


def _category_filter(path: tuple[int, ...]) -> str:
    return f"C:/{'/'.join(str(part) for part in path)}/"


def _collect_products(
    page: JsonPage,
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
    *,
    fq: str | None = None,
) -> PageRead:
    response = await _search_response(client, base_url, start, fq=fq)
    try:
        payload = response.json()
    except ValueError as error:
        raise observation_adapter.SourceReadError("vtex search response is not valid JSON") from error
    if not isinstance(payload, list):
        raise observation_adapter.SourceReadError("vtex search response is not a list")
    return payload, _resources_total(response.headers.get("resources"))


async def _probe_total(client: httpx.AsyncClient, base_url: str) -> int | None:
    response = await _get_response(
        client,
        f"{base_url}{_SEARCH_PATH}",
        params={"_from": 0, "_to": 0},
    )
    return _resources_total(response.headers.get("resources"))


async def _search_response(
    client: httpx.AsyncClient,
    base_url: str,
    start: int,
    *,
    fq: str | None = None,
) -> httpx.Response:
    params: dict[str, str | int] = {"_from": start, "_to": start + _PAGE_SIZE - 1}
    if fq is not None:
        params["fq"] = fq
    return await _get_response(client, f"{base_url}{_SEARCH_PATH}", params=params)


async def _get_response(
    client: httpx.AsyncClient,
    url: str,
    *,
    params: dict[str, str | int] | None = None,
) -> httpx.Response:
    attempt = 0
    while True:
        response = await client.get(url, params=params)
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

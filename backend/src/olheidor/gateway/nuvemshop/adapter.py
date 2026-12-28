"""Nuvemshop platform adapter: read one store through its UCP MCP endpoint."""

from __future__ import annotations

import decimal
import html.parser
import urllib.parse
import xml.etree.ElementTree
from typing import Any

import httpx

from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model
from olheidor.usecase.watch import model as watch_model

_PAGE_LIMIT = 50
_ATTRIBUTES = (
    model.AttributeDefinition(code="price", label="Price", value_type=model.ValueType.MONEY, unit="BRL"),
    model.AttributeDefinition(code="category", label="Category", value_type=model.ValueType.ENUM),
)


class _CollectionPageParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._h1_parts: list[str] = []
        self._in_h1 = False
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        name = tag.lower()
        if name == "h1":
            self._in_h1 = True
        elif name == "a":
            self.links.extend(value for key, value in attrs if key.lower() == "href" and value)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "h1":
            self._in_h1 = False

    def handle_data(self, data: str) -> None:
        if self._in_h1:
            self._h1_parts.append(data)

    @property
    def h1(self) -> str:
        return " ".join("".join(self._h1_parts).split())


class NuvemshopAdapter:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        store: model.SourceDescriptor,
        base_url: str,
    ) -> None:
        self._client = client
        self._store = store
        self._base_url = base_url.rstrip("/")

    @property
    def descriptor(self) -> model.SourceDescriptor:
        return self._store

    @property
    def attributes(self) -> tuple[model.AttributeDefinition, ...]:
        return _ATTRIBUTES

    async def read(self, criteria: watch_model.Criteria = ()) -> model.SourceSnapshot:
        """Read the store's collection-scoped catalog through UCP.

        Returns:
            The variant-keyed entity observations with the payload's declared total.

        Raises:
            SourceReadError: If discovery, the catalog, or the collection pages cannot be read.
        """
        try:
            endpoint = await _mcp_endpoint(self._client, self._base_url)
            products, declared_total = await _catalog(self._client, endpoint)
            categories = await _collection_categories(self._client, self._base_url, products)
        except httpx.HTTPError as error:
            raise observation_adapter.SourceReadError(
                f"nuvemshop read failed for {self._store.slug}: {error}"
            ) from error
        return model.SourceSnapshot(
            entities=_entities(products, categories, self._base_url),
            declared_total=declared_total,
        )


async def _mcp_endpoint(client: httpx.AsyncClient, base_url: str) -> str:
    response = await client.get(f"{base_url}/.well-known/ucp")
    response.raise_for_status()
    try:
        payload = response.json()
    except ValueError as error:
        raise observation_adapter.SourceReadError("store /.well-known/ucp is not valid JSON") from error
    for service in _shopping_services(payload):
        if isinstance(service, dict) and service.get("transport") == "mcp":
            endpoint = service.get("endpoint")
            if isinstance(endpoint, str):
                return endpoint
    raise observation_adapter.SourceReadError(f"store at {base_url} advertises no mcp service in /.well-known/ucp")


def _shopping_services(payload: Any) -> list[Any]:
    if not isinstance(payload, dict):
        return []
    ucp = payload.get("ucp")
    if not isinstance(ucp, dict):
        return []
    services = ucp.get("services")
    if not isinstance(services, dict):
        return []
    shopping = services.get("dev.ucp.shopping")
    return shopping if isinstance(shopping, list) else []


async def _catalog(client: httpx.AsyncClient, endpoint: str) -> tuple[list[dict[str, Any]], int | None]:
    products: list[dict[str, Any]] = []
    seen_product_ids: set[str] = set()
    seen_cursors: set[str] = set()
    declared_total: int | None = None
    cursor: str | None = None
    while True:
        page = await _search_page(client, endpoint, cursor)
        raw_products = page.get("products", [])
        if not isinstance(raw_products, list):
            raise observation_adapter.SourceReadError("nuvemshop search_catalog products is not a list")
        for product in raw_products:
            if not isinstance(product, dict) or product.get("id") is None:
                raise observation_adapter.SourceReadError("nuvemshop search_catalog returned a product without an id")
            product_id = str(product["id"])
            if product_id in seen_product_ids:
                continue
            seen_product_ids.add(product_id)
            products.append(product)
        pagination = page.get("pagination", {})
        if not isinstance(pagination, dict):
            raise observation_adapter.SourceReadError("nuvemshop search_catalog pagination is not an object")
        raw_total = pagination.get("total_count")
        if isinstance(raw_total, int) and not isinstance(raw_total, bool):
            if declared_total is not None and declared_total != raw_total:
                raise observation_adapter.SourceReadError("nuvemshop search_catalog total_count changed between pages")
            declared_total = raw_total
        if not pagination.get("has_next_page"):
            return products, declared_total
        next_cursor = pagination.get("cursor")
        if not isinstance(next_cursor, str) or not next_cursor:
            raise observation_adapter.SourceReadError("nuvemshop search_catalog reported another page without a cursor")
        if next_cursor in seen_cursors:
            raise observation_adapter.SourceReadError(f"nuvemshop search_catalog repeated cursor {next_cursor!r}")
        seen_cursors.add(next_cursor)
        cursor = next_cursor


async def _search_page(client: httpx.AsyncClient, endpoint: str, cursor: str | None) -> dict[str, Any]:
    pagination: dict[str, Any] = {"limit": _PAGE_LIMIT}
    if cursor is not None:
        pagination["cursor"] = cursor
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "search_catalog",
            "arguments": {"catalog": {"pagination": pagination}},
        },
    }
    response = await client.post(endpoint, json=body, headers={"Accept": "application/json"})
    response.raise_for_status()
    try:
        payload = response.json()
    except ValueError as error:
        raise observation_adapter.SourceReadError("ucp mcp response is not valid JSON") from error
    if "error" in payload:
        raise observation_adapter.SourceReadError(f"ucp mcp call failed: {payload['error']}")
    result = payload.get("result")
    if not isinstance(result, dict):
        raise observation_adapter.SourceReadError("ucp mcp response has no result")
    if result.get("isError"):
        raise observation_adapter.SourceReadError("ucp mcp search_catalog returned an error")
    structured = result.get("structuredContent")
    if not isinstance(structured, dict):
        raise observation_adapter.SourceReadError("ucp mcp response has no structuredContent")
    return structured


async def _collection_categories(
    client: httpx.AsyncClient,
    base_url: str,
    products: list[dict[str, Any]],
) -> dict[str, str]:
    product_paths = {_normalized_path(_product_url(product, base_url)) for product in products}
    if not product_paths:
        return {}
    sitemap_urls = await _sitemap_locs(client, f"{base_url}/sitemap.xml")
    categories: dict[str, str] = {}
    seen_paths: set[str] = set()
    for loc in sitemap_urls:
        path = _normalized_path(loc)
        if path == "/" or path in product_paths or path in seen_paths or _is_non_page(path):
            continue
        seen_paths.add(path)
        response = await client.get(loc)
        response.raise_for_status()
        parser = _CollectionPageParser()
        parser.feed(response.text)
        if not parser.h1:
            continue
        matched = [
            target
            for link in parser.links
            if (target := _normalized_path(urllib.parse.urljoin(loc, link))) in product_paths
        ]
        if not matched:
            continue
        for product_path in matched:
            categories.setdefault(product_path, parser.h1)
    return categories


async def _sitemap_locs(
    client: httpx.AsyncClient,
    sitemap_url: str,
    depth: int = 0,
) -> list[str]:
    response = await client.get(sitemap_url)
    response.raise_for_status()
    try:
        root = xml.etree.ElementTree.fromstring(response.content)
    except xml.etree.ElementTree.ParseError as error:
        raise observation_adapter.SourceReadError(f"store sitemap at {sitemap_url} is not valid XML") from error
    if _local_name(root.tag) == "sitemapindex":
        if depth >= 2:
            return []
        locs: list[str] = []
        for child in root.iter():
            if _local_name(child.tag) == "loc" and child.text:
                locs.extend(await _sitemap_locs(client, child.text.strip(), depth + 1))
        return locs
    return [element.text.strip() for element in root.iter() if _local_name(element.tag) == "loc" and element.text]


def _entities(
    products: list[dict[str, Any]],
    categories: dict[str, str],
    base_url: str,
) -> tuple[model.EntityObservation, ...]:
    entities: list[model.EntityObservation] = []
    seen_variant_ids: set[str] = set()
    for product in products:
        product_url = _product_url(product, base_url)
        category = categories.get(_normalized_path(product_url))
        if category is None:
            continue
        variants = product.get("variants", [])
        if not isinstance(variants, list):
            raise observation_adapter.SourceReadError("nuvemshop product variants is not a list")
        for variant in variants:
            if not isinstance(variant, dict) or variant.get("id") is None:
                raise observation_adapter.SourceReadError("nuvemshop product returned a variant without an id")
            variant_id = str(variant["id"])
            if variant_id in seen_variant_ids:
                continue
            seen_variant_ids.add(variant_id)
            values = (
                model.AttributeValue("price", model.TypedValue(money=_price(variant))),
                model.AttributeValue("category", model.TypedValue(enum=category)),
            )
            entities.append(
                model.EntityObservation(
                    source_entity_id=variant_id,
                    url=product_url,
                    title=_entity_title(product, variant),
                    values=values,
                )
            )
    return tuple(entities)


def _price(variant: dict[str, Any]) -> decimal.Decimal:
    price = variant.get("price")
    if not isinstance(price, dict):
        raise observation_adapter.SourceReadError("nuvemshop variant has no price")
    amount = price.get("amount")
    currency = price.get("currency")
    if not isinstance(amount, int) or isinstance(amount, bool):
        raise observation_adapter.SourceReadError("nuvemshop variant price amount is not integer cents")
    if currency != "BRL":
        raise observation_adapter.SourceReadError(f"nuvemshop price currency {currency!r} is not BRL")
    return (decimal.Decimal(amount) / decimal.Decimal(100)).quantize(decimal.Decimal("0.01"))


def _entity_title(product: dict[str, Any], variant: dict[str, Any]) -> str:
    product_title = product.get("title")
    if not isinstance(product_title, str) or not product_title.strip():
        raise observation_adapter.SourceReadError("nuvemshop product has no title")
    variant_title = variant.get("title")
    if isinstance(variant_title, str) and variant_title.strip():
        return f"{product_title.strip()} — {variant_title.strip()}"
    return product_title.strip()


def _product_url(product: dict[str, Any], base_url: str) -> str:
    url = product.get("url")
    if isinstance(url, str) and url:
        return url
    handle = product.get("handle")
    if isinstance(handle, str) and handle:
        return f"{base_url}/produtos/{handle}/"
    raise observation_adapter.SourceReadError("nuvemshop product has no url or handle")


def _normalized_path(url: str) -> str:
    path = urllib.parse.urlsplit(url).path or "/"
    if len(path) > 1:
        return path.rstrip("/") or "/"
    return path


def _is_non_page(path: str) -> bool:
    return path.endswith((".xml", ".md", ".txt", ".json"))


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]

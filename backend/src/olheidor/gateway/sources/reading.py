"""Read-side helpers shared by the platform adapters.

Rendered-only shops are fetched as plain HTTP HTML and read through the page's
schema.org Product JSON-LD; no browser executes the page.
"""

from __future__ import annotations

import dataclasses
import decimal
import html.parser
import json
import urllib.parse
import xml.etree.ElementTree
from collections.abc import Iterator, Sequence
from typing import Any

import httpx

from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model

_CENT = decimal.Decimal("0.01")
_IDENTIFIER_FIELDS = ("sku", "productID", "mpn", "identifier")


@dataclasses.dataclass(frozen=True, slots=True)
class ProductPage:
    title: str
    price: decimal.Decimal
    identifier: str | None


def money(raw: object) -> decimal.Decimal:
    """Parse a source money value into a two-decimal BRL amount.

    Args:
        raw: A decimal string, integer or Decimal the source published.

    Returns:
        The value quantized to two decimal places.

    Raises:
        SourceReadError: If the value is missing, boolean, non-numeric or not finite.
    """
    if raw is None or isinstance(raw, bool):
        raise observation_adapter.SourceReadError(f"invalid money value: {raw!r}")
    try:
        value = decimal.Decimal(str(raw).strip())
    except (decimal.InvalidOperation, ValueError) as error:
        raise observation_adapter.SourceReadError(f"invalid money value: {raw!r}") from error
    if not value.is_finite():
        raise observation_adapter.SourceReadError(f"invalid money value: {raw!r}")
    return value.quantize(_CENT, rounding=decimal.ROUND_HALF_UP)


def normalized_path(url: str) -> str:
    """Return a URL's path without a trailing slash, preserving the root slash.

    Args:
        url: The absolute or relative URL to inspect.

    Returns:
        The normalized path.
    """
    path = urllib.parse.urlsplit(url).path or "/"
    if len(path) > 1:
        return path.rstrip("/") or "/"
    return path


def is_non_page(path: str) -> bool:
    """Return whether a path is a non-HTML resource a sitemap walk should skip.

    Args:
        path: The normalized URL path.

    Returns:
        True for XML, Markdown, text and JSON paths.
    """
    return path.endswith((".xml", ".md", ".txt", ".json"))


class _JsonLdParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._in_json_ld = False
        self._buffer: list[str] = []
        self.blocks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "script":
            return
        types = [value for key, value in attrs if key.lower() == "type" and value]
        if any(value.strip().lower() == "application/ld+json" for value in types):
            self._in_json_ld = True
            self._buffer = []

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self._in_json_ld:
            self.blocks.append("".join(self._buffer))
            self._in_json_ld = False

    def handle_data(self, data: str) -> None:
        if self._in_json_ld:
            self._buffer.append(data)


class _LinkParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        for key, value in attrs:
            if key.lower() == "href" and value:
                self.links.append(value)


def page_links(html_text: str) -> tuple[str, ...]:
    """Return every anchor href found in an HTML page.

    Args:
        html_text: The page HTML to parse.

    Returns:
        The anchor hrefs in document order.
    """
    parser = _LinkParser()
    parser.feed(html_text)
    return tuple(parser.links)


def _iter_nodes(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        graph = value.get("@graph")
        if graph is not None:
            yield from _iter_nodes(graph)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_nodes(item)


def _is_product(node: dict[str, Any]) -> bool:
    types = node.get("@type")
    if isinstance(types, str):
        return types.strip().lower() == "product"
    if isinstance(types, list):
        return any(isinstance(item, str) and item.strip().lower() == "product" for item in types)
    return False


def _product_node(blocks: Sequence[str]) -> dict[str, Any] | None:
    for block in blocks:
        try:
            payload = json.loads(block)
        except ValueError:
            continue
        for node in _iter_nodes(payload):
            if _is_product(node):
                return node
    return None


def _offer(product: dict[str, Any]) -> dict[str, Any]:
    offers = product.get("offers")
    if isinstance(offers, dict):
        return offers
    if isinstance(offers, list):
        for offer in offers:
            if isinstance(offer, dict):
                return offer
    raise observation_adapter.SourceReadError("product page has no offer")


def _offer_price(offer: dict[str, Any]) -> object:
    for key in ("price", "lowPrice"):
        if offer.get(key) is not None:
            return offer[key]
    specification = offer.get("priceSpecification")
    if isinstance(specification, dict):
        for key in ("price", "minPrice"):
            if specification.get(key) is not None:
                return specification[key]
    raise observation_adapter.SourceReadError("product page offer has no price")


def _identifier(product: dict[str, Any]) -> str | None:
    for field in _IDENTIFIER_FIELDS:
        raw = product.get(field)
        if isinstance(raw, str | int) and not isinstance(raw, bool):
            text = str(raw).strip()
            if text:
                return text
    return None


def product_page_from_html(html_text: str) -> ProductPage:
    """Extract a schema.org Product from a page's JSON-LD blocks.

    Args:
        html_text: The rendered HTML of a product page.

    Returns:
        The product's title, price and optional identifier.

    Raises:
        SourceReadError: If the page has no Product JSON-LD, or misses a title, price or BRL currency.
    """
    parser = _JsonLdParser()
    parser.feed(html_text)
    product = _product_node(parser.blocks)
    if product is None:
        raise observation_adapter.SourceReadError("product page carries no Product JSON-LD")
    title = product.get("name")
    if not isinstance(title, str) or not title.strip():
        raise observation_adapter.SourceReadError("product page Product JSON-LD has no name")
    offer = _offer(product)
    raw_price = _offer_price(offer)
    currency = offer.get("priceCurrency")
    if currency != "BRL":
        raise observation_adapter.SourceReadError(f"product currency {currency!r} is not BRL")
    return ProductPage(title=title.strip(), price=money(raw_price), identifier=_identifier(product))


async def product_page(client: httpx.AsyncClient, url: str) -> ProductPage:
    """Fetch one product page and extract its Product JSON-LD.

    Args:
        client: The shared HTTP client.
        url: The product page URL to fetch.

    Returns:
        The page's product title, price and optional identifier.

    Raises:
        SourceReadError: If the page cannot be parsed as a BRL Product page.
    """
    response = await client.get(url)
    response.raise_for_status()
    return product_page_from_html(response.text)


def product_entity(url: str, page: ProductPage) -> model.EntityObservation:
    """Map one scraped product page to a price-only entity observation.

    Args:
        url: The product page URL, which keys the entity when the page has no identifier.
        page: The parsed product page.

    Returns:
        The price-only entity observation.
    """
    return model.EntityObservation(
        source_entity_id=page.identifier or normalized_path(url),
        url=url,
        title=page.title,
        values=(model.AttributeValue("price", model.TypedValue(money=page.price)),),
    )


async def read_products(client: httpx.AsyncClient, urls: Sequence[str]) -> tuple[model.EntityObservation, ...]:
    """Read each product URL and map every page to a price-only entity observation.

    Args:
        client: The shared HTTP client.
        urls: The product page URLs to read in order.

    Returns:
        One price-only entity observation per URL.

    Raises:
        SourceReadError: If a product page cannot be parsed as a BRL Product page.
    """
    pages = [await product_page(client, url) for url in urls]
    return tuple(product_entity(url, page) for url, page in zip(urls, pages, strict=True))


async def sitemap_locs(
    client: httpx.AsyncClient,
    sitemap_url: str,
    *,
    max_depth: int = 2,
) -> list[str]:
    """Read a sitemap or sitemap index and return its loc URLs.

    Args:
        client: The shared HTTP client.
        sitemap_url: The sitemap URL to fetch.
        max_depth: How deep to recurse through sitemap indexes.

    Returns:
        The sitemap's loc URLs in document order.

    Raises:
        SourceReadError: If the sitemap is not valid XML.
    """
    response = await client.get(sitemap_url)
    response.raise_for_status()
    try:
        root = xml.etree.ElementTree.fromstring(response.content)
    except xml.etree.ElementTree.ParseError as error:
        raise observation_adapter.SourceReadError(f"sitemap at {sitemap_url} is not valid XML") from error
    if _local_name(root.tag) == "sitemapindex":
        if max_depth <= 0:
            return []
        locs: list[str] = []
        for child in root.iter():
            if _local_name(child.tag) == "loc" and child.text:
                locs.extend(await sitemap_locs(client, child.text.strip(), max_depth=max_depth - 1))
        return locs
    return [element.text.strip() for element in root.iter() if _local_name(element.tag) == "loc" and element.text]


async def sitemap_product_urls(
    client: httpx.AsyncClient,
    sitemap_url: str,
    *,
    path_prefix: str,
) -> list[str]:
    """Read a sitemap and return its unique loc URLs under a path prefix.

    Args:
        client: The shared HTTP client.
        sitemap_url: The sitemap URL to fetch.
        path_prefix: The URL path prefix product pages share.

    Returns:
        The unique sitemap loc URLs whose path starts with the prefix, in order.

    Raises:
        SourceReadError: If the sitemap is not valid XML.
    """
    locs = await sitemap_locs(client, sitemap_url)
    urls: list[str] = []
    seen: set[str] = set()
    for loc in locs:
        if not normalized_path(loc).startswith(path_prefix) or loc in seen:
            continue
        seen.add(loc)
        urls.append(loc)
    return urls


async def listing_product_urls(
    client: httpx.AsyncClient,
    listing_url: str,
    *,
    path_prefix: str,
) -> list[str]:
    """Read a listing page and return the product links under a path prefix.

    Args:
        client: The shared HTTP client.
        listing_url: The listing page URL to fetch.
        path_prefix: The URL path prefix product links share.

    Returns:
        The unique absolute product link URLs under the prefix, in order.
    """
    response = await client.get(listing_url)
    response.raise_for_status()
    listing_path = normalized_path(listing_url)
    urls: list[str] = []
    seen: set[str] = set()
    for href in page_links(response.text):
        target = urllib.parse.urljoin(listing_url, href)
        path = normalized_path(target)
        if path == listing_path or not path.startswith(path_prefix) or target in seen:
            continue
        seen.add(target)
        urls.append(target)
    return urls


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]

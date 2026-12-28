"""Shopify platform adapter: read a store's products.json catalog."""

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

_PAGE_LIMIT = 250
_ATTRIBUTES = (
    source_attributes.PRICE,
    source_attributes.LIST_PRICE,
)


class ShopifyAdapter(source_base.HttpSourceAdapter):
    _attributes = _ATTRIBUTES
    _read_path = "/products.json"
    _platform = "shopify"

    async def read(self, criteria: watch_model.Criteria = ()) -> model.SourceSnapshot:
        """Read every page of the store's products.json catalog.

        Args:
            criteria: Unused; the catalog is read in full and criteria gate hits later.

        Returns:
            One entity per variant, carrying price and declared list price.

        Raises:
            SourceReadError: If the catalog cannot be read or a variant is malformed.
        """
        try:
            products = await _products(self._client, self._base_url)
        except httpx.HTTPError as error:
            raise self._read_error(error) from error
        return model.SourceSnapshot(entities=_entities(products, self._base_url))


async def _products(client: httpx.AsyncClient, base_url: str) -> list[dict[str, Any]]:
    products: list[dict[str, Any]] = []
    seen_product_ids: set[str] = set()
    page = 1
    while True:
        response = await client.get(
            f"{base_url}/products.json",
            params={"limit": _PAGE_LIMIT, "page": page},
        )
        response.raise_for_status()
        try:
            payload = response.json()
        except ValueError as error:
            raise observation_adapter.SourceReadError("shopify products.json is not valid JSON") from error
        raw_products = payload.get("products") if isinstance(payload, dict) else None
        if not isinstance(raw_products, list):
            raise observation_adapter.SourceReadError("shopify products.json has no products list")
        if not raw_products:
            return products
        new_products: list[dict[str, Any]] = []
        for product in raw_products:
            if not isinstance(product, dict) or product.get("id") is None:
                raise observation_adapter.SourceReadError("shopify product has no id")
            product_id = str(product["id"])
            if product_id in seen_product_ids:
                continue
            seen_product_ids.add(product_id)
            new_products.append(product)
        if not new_products:
            raise observation_adapter.SourceReadError("shopify products.json repeated a page without new products")
        products.extend(new_products)
        page += 1


def _entities(products: list[dict[str, Any]], base_url: str) -> tuple[model.EntityObservation, ...]:
    entities: list[model.EntityObservation] = []
    seen_variant_ids: set[str] = set()
    for product in products:
        product_title = product.get("title")
        if not isinstance(product_title, str) or not product_title.strip():
            raise observation_adapter.SourceReadError("shopify product has no title")
        handle = product.get("handle")
        if not isinstance(handle, str) or not handle.strip():
            raise observation_adapter.SourceReadError("shopify product has no handle")
        product_url = f"{base_url}/products/{handle.strip()}"
        variants = product.get("variants", [])
        if not isinstance(variants, list):
            raise observation_adapter.SourceReadError("shopify product variants is not a list")
        for variant in variants:
            if not isinstance(variant, dict) or variant.get("id") is None:
                raise observation_adapter.SourceReadError("shopify product returned a variant without an id")
            variant_id = str(variant["id"])
            if variant_id in seen_variant_ids:
                continue
            seen_variant_ids.add(variant_id)
            raw_price = variant.get("price")
            if raw_price is None or raw_price == "":
                raise observation_adapter.SourceReadError("shopify variant has no price")
            price = reading.money(raw_price)
            values: list[model.AttributeValue] = [
                model.AttributeValue("price", model.TypedValue(money=price)),
            ]
            list_price = _list_price(variant.get("compare_at_price"), price)
            if list_price is not None:
                values.append(model.AttributeValue("list_price", model.TypedValue(money=list_price)))
            entities.append(
                model.EntityObservation(
                    source_entity_id=variant_id,
                    url=product_url,
                    title=_entity_title(product_title, variant),
                    values=tuple(values),
                )
            )
    return tuple(entities)


def _list_price(raw: object, price: decimal.Decimal) -> decimal.Decimal | None:
    if raw is None or raw == "":
        return None
    compared = reading.money(raw)
    if compared <= price:
        return None
    return compared


def _entity_title(product_title: str, variant: dict[str, Any]) -> str:
    variant_title = variant.get("title")
    if isinstance(variant_title, str) and variant_title.strip():
        return f"{product_title.strip()} — {variant_title.strip()}"
    return product_title.strip()

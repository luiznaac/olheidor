"""Shared plumbing for the plain-HTTP platform adapters."""

from __future__ import annotations

from typing import ClassVar

import httpx

from olheidor.gateway.sources import reading
from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model
from olheidor.usecase.watch import model as watch_model


class HttpSourceAdapter:
    _attributes: ClassVar[tuple[model.AttributeDefinition, ...]]
    _read_path: ClassVar[str]
    _platform: ClassVar[str]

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
        return self._attributes

    @property
    def read_path(self) -> str:
        return self._read_path

    def _read_error(self, error: httpx.HTTPError) -> observation_adapter.SourceReadError:
        return observation_adapter.SourceReadError(f"{self._platform} read failed for {self._store.slug}: {error}")


class SitemapPageAdapter(HttpSourceAdapter):
    _sitemap_path: ClassVar[str]
    _product_path_prefix: ClassVar[str]

    async def read(self, criteria: watch_model.Criteria = ()) -> model.SourceSnapshot:
        """Read product pages discovered from the adapter's sitemap.

        Args:
            criteria: Unused; price-only coffee shops do not narrow reads by watch criteria.

        Returns:
            One price-only entity per product page and no declared total.

        Raises:
            SourceReadError: If the sitemap or a product page cannot be read or trusted.
        """
        try:
            urls = await reading.sitemap_product_urls(
                self._client,
                f"{self._base_url}{self._sitemap_path}",
                path_prefix=self._product_path_prefix,
            )
            entities = await reading.read_products(self._client, urls)
        except httpx.HTTPError as error:
            raise self._read_error(error) from error
        return model.SourceSnapshot(entities=entities)


class ListingPageAdapter(HttpSourceAdapter):
    _listing_path: ClassVar[str]
    _product_path_prefix: ClassVar[str]

    async def read(self, criteria: watch_model.Criteria = ()) -> model.SourceSnapshot:
        """Read the listing page, then each discovered product page's price.

        Args:
            criteria: Unused; price-only coffee shops do not narrow reads by watch criteria.

        Returns:
            One price-only entity per product page and no declared total.

        Raises:
            SourceReadError: If the listing or a product page cannot be read or trusted.
        """
        try:
            urls = await reading.listing_product_urls(
                self._client,
                f"{self._base_url}{self._listing_path}",
                path_prefix=self._product_path_prefix,
            )
            entities = await reading.read_products(self._client, urls)
        except httpx.HTTPError as error:
            raise self._read_error(error) from error
        return model.SourceSnapshot(entities=entities)

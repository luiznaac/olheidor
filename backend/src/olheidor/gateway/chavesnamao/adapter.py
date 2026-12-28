"""Chaves na Mão apartment-portal adapter: path-facet sweep with local price/area filtering."""

from __future__ import annotations

import urllib.parse

import httpx

from olheidor.gateway.sources import apartments, pagination
from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model
from olheidor.usecase.watch import model as watch_model


class ChavesNaMaoAdapter:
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
        return "/apartamentos-a-venda/pr-curitiba/<bairro>/ → ?pg=N"

    async def read(self, criteria: watch_model.Criteria = ()) -> model.SourceSnapshot:
        """Read the neighbourhood path facet, filtering price and area locally (robots.txt waived).

        The facet URL carries a trailing slash because the portal redirects a slashless path and the shared
        HTTP client does not follow redirects.

        Args:
            criteria: The watch criteria mapped onto the neighbourhood/room path facets and local filters.

        Returns:
            The locally-matching listing entities plus the bairro heading's declared total.

        Raises:
            SourceReadError: If a page cannot be read, no page declares a total, or a repeated page never ends.
        """
        criterion_neighbourhood = apartments.neighbourhood_value(criteria)
        url = _facet_url(apartments.neighbourhood_url(self._base_url, criterion_neighbourhood), criteria)
        try:
            walk = await pagination.read_listing_pages(
                self._client,
                url=url,
                params={},
                page_param="pg",
            )
        except httpx.HTTPError as error:
            msg = f"chavesnamao read failed for {self._source.slug}: {error}"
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


def _facet_url(base_url: str, criteria: watch_model.Criteria) -> str:
    url = base_url
    rooms = apartments.room_count(criteria)
    if rooms is not None:
        url = apartments.append_path_facet(url, f"{rooms}-quartos")
    return _with_trailing_slash(url)


def _with_trailing_slash(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    path = parts.path if parts.path.endswith("/") else f"{parts.path}/"
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, parts.query, parts.fragment))

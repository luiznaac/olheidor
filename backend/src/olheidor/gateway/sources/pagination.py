"""Paged result-grid walk shared by the plain-HTTP listing portal adapters."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping

import httpx

from olheidor.gateway.sources import markup
from olheidor.usecase.observation import adapter as observation_adapter

_MAX_PAGES = 1000


@dataclasses.dataclass(frozen=True, slots=True)
class ListingWalk:
    cards: tuple[markup.ListingCard, ...]
    declared_total: int | None
    neighbourhood: str | None = None


async def read_listing_pages(
    client: httpx.AsyncClient,
    *,
    url: str,
    params: Mapping[str, str],
    page_param: str,
    headers: Mapping[str, str] | None = None,
) -> ListingWalk:
    """Walk a portal's result pages until an empty or 404 page past the end.

    A page whose declared total drifts during the walk (a live portal adds or removes a listing) does not
    fail the read; the latest declared total is returned so coverage closes only when the count matches it.
    A 403 on a later page ends the walk, keeping the cards already read (a portal's WAF blocking deep paging).

    Args:
        client: The shared async HTTP client.
        url: The filtered result page URL (neighbourhood path facet included).
        params: Query filters sent with every page request.
        page_param: The portal's page query parameter name.
        headers: Optional request headers sent with every page request.

    Returns:
        The deduplicated listing cards and the heading's declared total.

    Raises:
        SourceReadError: If no page declares a total, paging repeats or paging never ends.
        httpx.HTTPError: If a page request fails.
    """
    collected: list[markup.ListingCard] = []
    seen_keys: set[str] = set()
    declared_total: int | None = None
    neighbourhood: str | None = None
    page = 1
    while True:
        if page > _MAX_PAGES:
            msg = f"listing pages at {url} did not end after {_MAX_PAGES} pages"
            raise observation_adapter.SourceReadError(msg)
        response = await client.get(url, params={**params, page_param: str(page)}, headers=headers)
        if page > 1 and response.status_code in {403, 404}:
            break
        response.raise_for_status()
        document = markup.parse_document(response.text)
        if neighbourhood is None:
            neighbourhood = markup.neighbourhood_from_heading(document)
        page_total = markup.declared_total(document)
        if page_total is not None:
            declared_total = page_total
        elif declared_total is None:
            msg = f"listing page at {url} declares no total"
            raise observation_adapter.SourceReadError(msg)
        cards = markup.listing_cards(document, str(response.url))
        if not cards:
            break
        new_keys = {card.key for card in cards} - seen_keys
        if page > 1 and not new_keys:
            msg = f"listing pages at {url} repeated the previous page instead of ending"
            raise observation_adapter.SourceReadError(msg)
        for card in cards:
            if card.key in seen_keys:
                continue
            seen_keys.add(card.key)
            collected.append(card)
        page += 1
    return ListingWalk(cards=tuple(collected), declared_total=declared_total, neighbourhood=neighbourhood)

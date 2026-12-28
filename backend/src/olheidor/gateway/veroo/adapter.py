"""Veroo platform adapter: read the /loja/cafes listing, then each product page."""

from __future__ import annotations

from olheidor.gateway.sources import attributes as source_attributes
from olheidor.gateway.sources import base as source_base

_ATTRIBUTES = (source_attributes.PRICE,)


class VerooAdapter(source_base.ListingPageAdapter):
    _attributes = _ATTRIBUTES
    _read_path = "/loja/cafes → product page (JSON-LD)"
    _platform = "veroo"
    _listing_path = "/loja/cafes"
    _product_path_prefix = "/loja/cafes/"

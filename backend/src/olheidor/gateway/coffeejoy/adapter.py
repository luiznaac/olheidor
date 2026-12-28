"""coffee&joy platform adapter: read the category listing, then each product page."""

from __future__ import annotations

from olheidor.gateway.sources import attributes as source_attributes
from olheidor.gateway.sources import base as source_base

_ATTRIBUTES = (source_attributes.PRICE,)


class CoffeeJoyAdapter(source_base.ListingPageAdapter):
    _attributes = _ATTRIBUTES
    _read_path = "/store/categorias/cafes → product page (JSON-LD)"
    _platform = "coffee&joy"
    _listing_path = "/store/categorias/cafes"
    _product_path_prefix = "/store/categorias/cafes/"

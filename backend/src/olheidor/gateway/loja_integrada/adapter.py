"""Loja Integrada platform adapter: read the product sitemap, then each page."""

from __future__ import annotations

from olheidor.gateway.sources import attributes as source_attributes
from olheidor.gateway.sources import base as source_base

_ATTRIBUTES = (source_attributes.PRICE,)


class LojaIntegradaAdapter(source_base.SitemapPageAdapter):
    _attributes = _ATTRIBUTES
    _read_path = "/sitemap/product-1.xml → product page (JSON-LD)"
    _platform = "loja integrada"
    _sitemap_path = "/sitemap/product-1.xml"
    _product_path_prefix = "/produto/"

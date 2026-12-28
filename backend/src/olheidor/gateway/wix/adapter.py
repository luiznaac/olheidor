"""Wix platform adapter: read the product sitemap, then each rendered page."""

from __future__ import annotations

from olheidor.gateway.sources import attributes as source_attributes
from olheidor.gateway.sources import base as source_base

_ATTRIBUTES = (source_attributes.PRICE,)


class WixAdapter(source_base.SitemapPageAdapter):
    _attributes = _ATTRIBUTES
    _read_path = "/sitemap.xml → product page (rendered JSON-LD)"
    _platform = "wix"
    _sitemap_path = "/sitemap.xml"
    _product_path_prefix = "/product"

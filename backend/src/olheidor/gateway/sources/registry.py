"""Source adapter registry — resolves a source descriptor to its platform adapter."""

from __future__ import annotations

from collections.abc import Callable, Mapping

import httpx

from olheidor.gateway.chavesnamao import adapter as chavesnamao_adapter
from olheidor.gateway.coffeejoy import adapter as coffeejoy_adapter
from olheidor.gateway.loja_integrada import adapter as loja_integrada_adapter
from olheidor.gateway.manifesto import adapter as manifesto_adapter
from olheidor.gateway.nuvemshop import adapter as nuvemshop_adapter
from olheidor.gateway.pipeimob import adapter as pipeimob_adapter
from olheidor.gateway.shopify import adapter as shopify_adapter
from olheidor.gateway.tray import adapter as tray_adapter
from olheidor.gateway.veroo import adapter as veroo_adapter
from olheidor.gateway.vtex import adapter as vtex_adapter
from olheidor.gateway.wix import adapter as wix_adapter
from olheidor.gateway.woocommerce import adapter as woocommerce_adapter
from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model
from olheidor.usecase.sweep import gateway as sweep_gateway

type AdapterFactory = Callable[[model.SourceDescriptor], observation_adapter.ISourceAdapter]
type AdapterClass = Callable[..., observation_adapter.ISourceAdapter]


class SourceAdapterRegistry:
    def __init__(self, factories: Mapping[str, AdapterFactory] | None = None) -> None:
        self._factories: dict[str, AdapterFactory] = dict(factories or {})

    def resolve(self, source: model.SourceDescriptor) -> observation_adapter.ISourceAdapter:
        """Return the adapter registered for the source's platform."""
        factory = self._factories.get(source.platform)
        if factory is None:
            msg = f"no adapter is configured for source {source.slug} ({source.platform})"
            raise sweep_gateway.SourceNotConfiguredError(msg)
        return factory(source)


def _base_url_for(base_urls: Mapping[str, str], source: model.SourceDescriptor) -> str:
    base_url = base_urls.get(source.slug)
    if not base_url:
        msg = f"no base_url is configured for source {source.slug}"
        raise sweep_gateway.SourceNotConfiguredError(msg)
    return base_url


def _factory(
    client: httpx.AsyncClient,
    base_urls: Mapping[str, str],
    adapter_class: AdapterClass,
) -> AdapterFactory:
    def build(source: model.SourceDescriptor) -> observation_adapter.ISourceAdapter:
        return adapter_class(client, store=source, base_url=_base_url_for(base_urls, source))

    return build


def _apartment_factory(
    client: httpx.AsyncClient,
    base_urls: Mapping[str, str],
    adapter_class: AdapterClass,
) -> AdapterFactory:
    def build(source: model.SourceDescriptor) -> observation_adapter.ISourceAdapter:
        return adapter_class(client, source=source, base_url=_base_url_for(base_urls, source))

    return build


def build_source_adapters(client: httpx.AsyncClient, base_urls: Mapping[str, str]) -> SourceAdapterRegistry:
    """Build the platform adapters the sweep resolves, keyed by source platform."""
    adapter_classes: dict[str, AdapterClass] = {
        "nuvemshop": nuvemshop_adapter.NuvemshopAdapter,
        "shopify": shopify_adapter.ShopifyAdapter,
        "woocommerce": woocommerce_adapter.WooCommerceAdapter,
        "loja_integrada": loja_integrada_adapter.LojaIntegradaAdapter,
        "tray": tray_adapter.TrayAdapter,
        "wix": wix_adapter.WixAdapter,
        "manifesto": manifesto_adapter.ManifestoAdapter,
        "veroo": veroo_adapter.VerooAdapter,
        "coffeejoy": coffeejoy_adapter.CoffeeJoyAdapter,
        "vtex": vtex_adapter.VtexAdapter,
    }
    factories: dict[str, AdapterFactory] = {
        platform: _factory(client, base_urls, adapter_class) for platform, adapter_class in adapter_classes.items()
    }
    factories["pipeimob"] = _apartment_factory(client, base_urls, pipeimob_adapter.PipeImobAdapter)
    factories["chavesnamao"] = _apartment_factory(client, base_urls, chavesnamao_adapter.ChavesNaMaoAdapter)
    return SourceAdapterRegistry(factories)

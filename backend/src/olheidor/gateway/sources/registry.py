"""Source adapter registry — resolves a source descriptor to its platform adapter."""

from __future__ import annotations

from collections.abc import Callable, Mapping

import httpx

from olheidor.gateway.nuvemshop import adapter as nuvemshop_adapter
from olheidor.gateway.vtex import adapter as vtex_adapter
from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model
from olheidor.usecase.sweep import gateway as sweep_gateway

type AdapterFactory = Callable[[model.SourceDescriptor], observation_adapter.ISourceAdapter]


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


def build_source_adapters(client: httpx.AsyncClient, base_urls: Mapping[str, str]) -> SourceAdapterRegistry:
    """Build the platform adapters the sweep resolves, keyed by source platform."""

    def base_url_for(source: model.SourceDescriptor) -> str:
        base_url = base_urls.get(source.slug)
        if not base_url:
            msg = f"no base_url is configured for source {source.slug}"
            raise sweep_gateway.SourceNotConfiguredError(msg)
        return base_url

    def nuvemshop(source: model.SourceDescriptor) -> observation_adapter.ISourceAdapter:
        return nuvemshop_adapter.NuvemshopAdapter(client, store=source, base_url=base_url_for(source))

    def vtex(source: model.SourceDescriptor) -> observation_adapter.ISourceAdapter:
        return vtex_adapter.VtexAdapter(client, store=source, base_url=base_url_for(source))

    return SourceAdapterRegistry({"nuvemshop": nuvemshop, "vtex": vtex})

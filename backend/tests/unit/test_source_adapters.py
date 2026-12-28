from __future__ import annotations

import httpx
import pytest

from olheidor.gateway.chavesnamao import adapter as chavesnamao_adapter
from olheidor.gateway.pipeimob import adapter as pipeimob_adapter
from olheidor.gateway.sources import registry
from olheidor.usecase.sweep import gateway as sweep_gateway
from tests import fixtures


async def test_builds_the_apartment_portal_adapters_from_the_configured_base_urls() -> None:
    async with httpx.AsyncClient() as client:
        adapters = registry.build_source_adapters(
            client,
            {
                "una": "https://una.example",
                "chavesnamao": "https://chaves.example",
            },
        )

        assert isinstance(adapters.resolve(fixtures.UNA_SOURCE), pipeimob_adapter.PipeImobAdapter)
        assert isinstance(adapters.resolve(fixtures.CHAVES_SOURCE), chavesnamao_adapter.ChavesNaMaoAdapter)


async def test_missing_base_url_leaves_the_source_unconfigured() -> None:
    async with httpx.AsyncClient() as client:
        adapters = registry.build_source_adapters(client, {})

        with pytest.raises(sweep_gateway.SourceNotConfiguredError):
            adapters.resolve(fixtures.UNA_SOURCE)

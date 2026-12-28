"""The self-health base URL derives from the configured HTTP port unless a host is set."""

from __future__ import annotations

import pytest

from olheidor.application import container as container_module
from olheidor.application import settings as settings_module
from olheidor.usecase.commons import exceptions


def test_settings_default_to_the_canonical_dev_ports(monkeypatch) -> None:
    monkeypatch.delenv("HTTP_PORT", raising=False)
    monkeypatch.delenv("MYSQL__PORT", raising=False)

    settings = settings_module.Settings(_env_file=None)

    assert settings.http_port == 8160
    assert settings.mysql.port == 8162


def test_app_host_derives_from_the_configured_http_port(monkeypatch) -> None:
    monkeypatch.delenv("GATEWAYS__APP__HOST", raising=False)

    settings = settings_module.Settings(_env_file=None, http_port=9101)

    assert settings.app_host == "http://localhost:9101"


def test_an_explicit_gateway_host_still_wins(monkeypatch) -> None:
    monkeypatch.setenv("GATEWAYS__APP__HOST", "http://api.internal:8080")

    settings = settings_module.Settings(_env_file=None, http_port=9101)

    assert settings.app_host == "http://api.internal:8080"


async def test_container_builds_the_self_health_gateway_from_the_derived_host(monkeypatch) -> None:
    captured: list[str] = []

    class _RecordingGateway:
        def __init__(self, _client: object, base_url: str) -> None:
            captured.append(base_url)

        async def is_healthy(self) -> bool:
            return True

    monkeypatch.delenv("GATEWAYS__APP__HOST", raising=False)
    monkeypatch.setattr(container_module, "AppHealthGateway", _RecordingGateway)
    settings = settings_module.Settings(_env_file=None, http_port=9102)

    instance = container_module.Container(settings)
    try:
        assert captured == ["http://localhost:9102"]
    finally:
        await instance.aclose()


def test_chameidor_callback_host_derives_from_the_configured_http_port(monkeypatch) -> None:
    monkeypatch.delenv("GATEWAYS__CHAMEIDOR__CALLBACK_HOST", raising=False)

    settings = settings_module.Settings(_env_file=None, http_port=9101)

    assert settings.chameidor_callback_host == "localhost:9101"


def test_chameidor_and_source_settings_read_their_env_names(monkeypatch) -> None:
    monkeypatch.setenv("GATEWAYS__CHAMEIDOR__HOST", "http://chameidor.internal:8100")
    monkeypatch.setenv("GATEWAYS__CHAMEIDOR__TOKEN", "olheidor-token")
    monkeypatch.setenv("GATEWAYS__CHAMEIDOR__CALLBACK_HOST", "olheidor:8080")
    monkeypatch.setenv("CHAMEIDOR_TOKEN", "chameidor-token")
    monkeypatch.setenv("SOURCES__BASE_URLS", '{"bixo": "https://bixo.example"}')

    settings = settings_module.Settings(_env_file=None, http_port=9101)

    assert settings.gateways.chameidor.host == "http://chameidor.internal:8100"
    assert settings.gateways.chameidor.token == "olheidor-token"
    assert settings.chameidor_callback_host == "olheidor:8080"
    assert settings.chameidor_token == "chameidor-token"
    assert settings.sweep_callback_token == "chameidor-token"
    assert settings.sources.base_urls == {"bixo": "https://bixo.example"}


def test_sweep_callback_token_uses_the_dev_fixture_outside_prod(monkeypatch) -> None:
    monkeypatch.delenv("CHAMEIDOR_TOKEN", raising=False)

    settings = settings_module.Settings(_env_file=None, app_env="dev")

    assert settings.sweep_callback_token == "dev-chameidor-fixture-token"


def test_sweep_callback_token_requires_chameidor_token_in_prod(monkeypatch) -> None:
    monkeypatch.delenv("CHAMEIDOR_TOKEN", raising=False)
    settings = settings_module.Settings(_env_file=None, app_env="prod")

    with pytest.raises(exceptions.ConfigurationError):
        _ = settings.sweep_callback_token

"""Entrypoint — the `Boot.kt` equivalent.

`app` is what uvicorn imports (`olheidor.application.boot:app`).
`main()` is the `python -m olheidor.application.boot` / `poe run` entrypoint.
"""

from __future__ import annotations

from fastapi import FastAPI

from olheidor.application.container import Container
from olheidor.application.settings import Settings
from olheidor.application.telemetry import build_telemetry
from olheidor.usecase.commons.logging import configure_logging


def build_app() -> FastAPI:
    settings = Settings()
    telemetry = build_telemetry(settings)
    configure_logging(settings.log_level, json=settings.log_as_json, resource=telemetry.resource.attributes)
    telemetry.install_log_bridge()
    container = Container(settings, telemetry=telemetry)
    container.app.state.container = container
    return container.app


app = build_app()


def main() -> None:
    import uvicorn

    settings = Settings()
    uvicorn.run(
        "olheidor.application.boot:app",
        host="0.0.0.0",  # containerised service
        port=settings.http_port,
        reload=settings.is_dev,
        access_log=False,
    )


if __name__ == "__main__":
    main()

"""`POST /sweep` — the bearer-authenticated chameidor tick that wakes the daily sweep."""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Request

from olheidor.httpapi import schema
from olheidor.usecase.commons import exceptions
from olheidor.usecase.sweep import model
from olheidor.usecase.sweep import service as sweep_service


class SweepController:
    def __init__(self, service: sweep_service.SweepService, *, callback_token: str) -> None:
        self._service = service
        self._callback_token = callback_token

    def router(self) -> APIRouter:
        router = APIRouter(tags=["sweep"])

        @router.post(model.SWEEP_ENDPOINT)
        async def sweep(request: Request) -> schema.SweepResponse:
            _authorize(request, self._callback_token)
            return schema.SweepResponse.from_domain(await self._service.run())

        return router


def _authorize(request: Request, expected_token: str) -> None:
    scheme, _, credential = request.headers.get("Authorization", "").partition(" ")
    credential = credential.strip()
    if scheme.lower() != "bearer" or not credential:
        raise exceptions.UnauthorizedError("missing bearer credential")
    if not hmac.compare_digest(credential.encode("utf-8"), expected_token.encode("utf-8")):
        raise exceptions.UnauthorizedError("invalid bearer credential")

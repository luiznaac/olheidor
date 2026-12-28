"""Ensure the one shared 06:00 sweep task exists in chameidor (ADR 0005)."""

from __future__ import annotations

from olheidor.usecase.commons.logging import get_logger
from olheidor.usecase.sweep import gateway, model

_log = get_logger(__name__)


class EnsureSweepTask:
    def __init__(
        self,
        scheduler: gateway.ISweepScheduler,
        *,
        host: str,
        endpoint: str = model.SWEEP_ENDPOINT,
        cron: str = model.SWEEP_CRON,
    ) -> None:
        self._scheduler = scheduler
        self._host = host
        self._endpoint = endpoint
        self._cron = cron

    async def ensure(self) -> bool:
        """Register the sweep task only when none matches.

        Returns:
            Whether a new periodic task was registered.
        """
        tasks = await self._scheduler.registered_tasks()
        exists = any(
            task.type == model.PERIODIC_TASK_TYPE
            and task.host == self._host
            and task.endpoint == self._endpoint
            and task.cron == self._cron
            for task in tasks
        )
        if exists:
            return False
        await self._scheduler.register_periodic(
            model.TaskRegistration(host=self._host, endpoint=self._endpoint, cron=self._cron)
        )
        _log.info("sweep.task_registered", host=self._host, endpoint=self._endpoint, cron=self._cron)
        return True

"""Chameidor task registration gateway — the periodic sweep task and its read-back."""

from __future__ import annotations

import httpx

from olheidor.usecase.sweep import gateway, model

_TASK_LIST_LIMIT = 100


class ChameidorTaskGateway:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        base_url: str,
        token: str,
        system_name: str = model.SWEEP_SYSTEM_NAME,
    ) -> None:
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._system_name = system_name

    async def registered_tasks(self) -> list[model.RegisteredTask]:
        """Return this system's tasks already held by chameidor.

        Returns:
            The registered tasks chameidor reports for this external system.

        Raises:
            TaskRegistrationError: If chameidor answers non-2xx or a malformed task list.
        """
        response = await self._client.get(
            f"{self._base_url}/tasks",
            params={"created_by": self._system_name, "limit": _TASK_LIST_LIMIT},
            headers=self._headers(),
        )
        if not response.is_success:
            msg = f"chameidor task list failed with status {response.status_code}"
            raise gateway.TaskRegistrationError(msg)
        try:
            payload = response.json()
        except ValueError as error:
            raise gateway.TaskRegistrationError("chameidor task list is not valid JSON") from error
        if not isinstance(payload, list):
            raise gateway.TaskRegistrationError("chameidor task list is not a JSON array")
        return [_parse_task(item) for item in payload]

    async def register_periodic(self, registration: model.TaskRegistration) -> None:
        """Register one periodic task with chameidor.

        Args:
            registration: The host, endpoint and cron expression to register.

        Raises:
            TaskRegistrationError: If chameidor answers non-2xx.
        """
        response = await self._client.post(
            f"{self._base_url}/tasks/periodic",
            json={
                "host": registration.host,
                "endpoint": registration.endpoint,
                "cron": registration.cron,
            },
            headers=self._headers(),
        )
        if not response.is_success:
            msg = f"chameidor rejected the periodic task registration with status {response.status_code}"
            raise gateway.TaskRegistrationError(msg)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}


def _parse_task(item: object) -> model.RegisteredTask:
    if not isinstance(item, dict):
        raise gateway.TaskRegistrationError("chameidor returned a non-object task")
    task_type = item.get("type")
    host = item.get("host")
    endpoint = item.get("endpoint")
    cron = item.get("cron")
    if not isinstance(task_type, str) or not isinstance(host, str) or not isinstance(endpoint, str):
        raise gateway.TaskRegistrationError("chameidor returned a task without type, host or endpoint")
    if cron is not None and not isinstance(cron, str):
        raise gateway.TaskRegistrationError("chameidor returned a task with a non-string cron")
    return model.RegisteredTask(type=task_type, host=host, endpoint=endpoint, cron=cron)

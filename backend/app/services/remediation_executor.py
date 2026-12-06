"""Fixed broker protocol. No shell, Docker SDK/socket, model input or arbitrary URL.

Future broker restart contract: authenticate the caller, verify pinned project/resource
and full runtime ID against broker-owned inventory and Compose labels; enforce a
durable single-use execution UUID, deadline, cooldown and emergency interlock; never
accept commands or container names. No restart transport is installed in this release.
"""
import json
from datetime import datetime, timezone
from typing import Literal, Protocol
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field


class ExecutorFailure(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


class HealthSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    resource_id: str
    runtime_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    service: Literal["minishop"]
    observed_at: str
    healthy: bool
    running: bool
    cpu_percent: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    memory_bytes: int | None = Field(default=None, ge=0)


class RestrictedExecutor(Protocol):
    async def inspect(self, resource_id: UUID, runtime_id: str, *, diagnostics: bool = False) -> dict: ...
    async def restart(self, resource_id: UUID, runtime_id: str, execution_id: UUID) -> None: ...


class BrokerExecutor:
    def __init__(self, settings, *, transport=None):
        self.settings = settings
        self.transport = transport

    async def inspect(self, resource_id, runtime_id, *, diagnostics=False):
        config = self.settings
        if config.remediation_emergency_disabled:
            raise ExecutorFailure("emergency_disabled")
        if not config.remediation_readonly_enabled or not config.remediation_broker_token.get_secret_value():
            raise ExecutorFailure("executor_disabled")
        if resource_id != config.remediation_resource_id or runtime_id != config.remediation_runtime_id:
            raise ExecutorFailure("identity_mismatch")
        endpoint = "diagnostics" if diagnostics else "health"
        async with httpx.AsyncClient(timeout=config.remediation_timeout_seconds, trust_env=False,
                                     follow_redirects=False, transport=self.transport) as client:
            async with client.stream("GET", f"{config.remediation_broker_url}/v1/minishop/{endpoint}",
                params={"resource_id": str(resource_id), "runtime_id": runtime_id},
                headers={"Authorization": "Bearer " + config.remediation_broker_token.get_secret_value(),
                         "Accept-Encoding": "identity"}) as response:
                if response.status_code != 200:
                    raise ExecutorFailure("broker_unavailable")
                if response.headers.get("content-encoding", "identity") != "identity":
                    raise ExecutorFailure("invalid_broker_response")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > 8192:
                        raise ExecutorFailure("invalid_broker_response")
        try:
            snapshot = HealthSnapshot.model_validate(json.loads(body))
            stamp = datetime.fromisoformat(snapshot.observed_at.replace("Z", "+00:00"))
            if stamp.tzinfo is None or not 0 <= (datetime.now(timezone.utc) - stamp).total_seconds() <= 30:
                raise ValueError("stale snapshot")
            if snapshot.resource_id != str(resource_id) or snapshot.runtime_id != runtime_id:
                raise ValueError("identity mismatch")
            return snapshot.model_dump()
        except (ValueError, TypeError):
            raise ExecutorFailure("invalid_broker_response") from None

    async def restart(self, resource_id, runtime_id, execution_id):
        # Deliberately no enabling config, HTTP POST, subprocess, or Docker access.
        raise ExecutorFailure("actual_restart_disabled")

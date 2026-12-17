"""No network or Docker. The disposable GCP exercise is a separate explicit harness."""
import asyncio
import time
from uuid import UUID

import pytest
from pydantic import SecretStr

from app.models import Incident
from app.services import recovery, remediation_service
from conftest import TestingSessionLocal
from test_incident_api import records
from test_remediation import setup, proposal, execute


def enable(config):
    config.remediation_readonly_enabled = config.remediation_restart_enabled = True
    config.remediation_restart_token = SecretStr("x" * 48)


def test_opt_in_and_stale_approval(client, setup):
    auth, payload, config = setup
    restart = dict(payload, action="minishop_restart")
    assert client.post("/api/remediation/proposals", headers=auth, json=restart).status_code == 409
    enable(config)
    row = proposal(client, setup, action="minishop_restart")
    config.remediation_runtime_id = "b" * 64
    assert execute(client, setup, row, dry_run=False).status_code == 422


@pytest.mark.parametrize("failure", ["epoch", "errors", "timeout", "stop"])
def test_unverified_recovery_escalates(client, setup, monkeypatch, failure):
    auth, payload, config = setup
    enable(config)
    row = proposal(client, setup, action="minishop_restart")

    class Fake:
        started = time.time() - 20

        async def identity(self, runtime):
            return self.started

        async def restart(self, *args, **kwargs):
            if failure == "epoch":
                return self.started
            if failure == "timeout":
                raise TimeoutError()
            self.started = time.time()
            return self.started

    async def probe():
        if failure == "stop":
            url = "/api/remediation/projects/" + payload["project_id"] + "/control"
            response = await asyncio.to_thread(client.post, url, headers=auth,
                                               json={"expected_version": 1, "disabled": True})
            assert response.status_code == 200
        return True

    monkeypatch.setattr(remediation_service, "BrokerExecutor", lambda _: Fake())
    monkeypatch.setattr(recovery, "probe", probe)
    monkeypatch.setattr(recovery, "scrape", lambda _: dict(process_start=time.time(), sample_time=time.time(), counter=1))
    result = execute(client, setup, row, dry_run=False).json()
    assert result["state"] == ("CANCELLED" if failure == "stop" else "FAILED")
    assert result["result"]["code"] == dict(epoch="restart_epoch_unconfirmed", timeout="timeout",
        errors="post_restart_http_errors", stop="emergency_disabled")[failure]
    assert not result["health"]["recovery_claimed"]
    with TestingSessionLocal() as db:
        incident = db.get(Incident, UUID(payload["incident_id"]))
        assert incident.status.value == "open" and incident.severity.value == "critical"

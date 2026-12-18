"""Disposable Phase 13 integration. Real probes, scrapes, detector and restart."""
import os
import time
from pathlib import Path
from uuid import UUID
import json
import re
import asyncio
import httpx
from sqlalchemy import select
from fastapi import HTTPException

from app.core.config import get_settings
from app.database.connection import SessionLocal
from app.models import User, Project, InfrastructureResource, Incident, AuditLog
from app.models.user import UserRole
from app.models.remediation import RemediationExecution
from app.services import automatic_detection as detector, autonomous_recovery as policy
from app.services.demonstration_mode import change_mode
from app.services.prometheus_service import PrometheusClient
from app.schemas.remediation import ControlWrite

s = get_settings()
assert s.environment == "test" and s.database_url == "postgresql+psycopg://test@db/test"
fixture = json.loads(Path("/fixtures/binding").read_text())
assert re.fullmatch("phase12-[a-f0-9]{12}", fixture["compose_project"])
project, rid = UUID(fixture["project_id"]), UUID(fixture["resource_id"])
runtime = fixture["runtime_id"]
assert rid == s.remediation_resource_id and runtime == s.remediation_runtime_id
assert not s.autonomous_recovery_enabled
s.autonomous_recovery_enabled = s.auto_detector_enabled = True
fail = os.environ["SCENARIO"] == "auto-fail"


class Source(PrometheusClient):
    # Substitute the disposable relay's pinned ID for the host-wide exporter.
    def query_container_metrics(self):
        return [{"service": "minishop", "container_id": runtime}]


def source():
    return Source(s.prometheus_url, timeout_seconds=3)


def fault():
    with httpx.Client(transport=httpx.HTTPTransport(uds="/control/control.sock"),
                      headers={"Authorization": "Bearer " + Path("/fixtures/demo").read_text().strip()},
                      base_url="http://localhost/demo/") as client:
        assert client.post("activate").status_code == 200
        assert client.post("probe").status_code == 500


with SessionLocal() as db:
    user = User(full_name="Operator", email="operator@example.invalid", hashed_password="disabled",
                role=UserRole.DEVOPS_ENGINEER)
    resource = InfrastructureResource(project=Project(id=project, name="Isolated", owner=user),
        id=rid, resource_type="docker_container", resource_name="minishop:"+runtime,
        prometheus_job="docker-containers")
    db.add(resource)
    db.commit()

    def arm():
        return policy.configure(db, user, project, policy.PolicyWrite(enabled=True, resource_id=rid,
            expected_revision=policy.status(db, project, s)["revision"]), s)

    def deny():
        try:
            arm()
        except HTTPException as exc:
            assert exc.status_code == 409
            db.rollback()
        else:
            raise AssertionError("Unexpected grant")

    change_mode(db, resource, user, "manual", 0, validate_enable=lambda r: None)
    deny()
    change_mode(db, resource, user, "aiops", detector.latest(db, rid, ["demonstration_mode"]).id,
                validate_enable=lambda r: None)
    assert arm()["enabled"]
    for stop in [True, False]:
        policy.ops.set_control(db, user, project, ControlWrite(disabled=stop,
            expected_version=policy.ops.control_read(db, project, s)["version"]), s)
        if stop:
            deny()
    assert not policy.status(db, project, s)["enabled"]
    assert arm()["enabled"]
    print("PASS manual denial, emergency stop, sticky disarm")
    worker = detector.AutomaticDetector(None, SessionLocal, source)
    time.sleep(6)
    worker.process(rid)
    assert detector.latest(db, rid, [detector.SUCCESS]).details["result"]["state"] == "baseline"
    if fail:
        from app.services import recovery
        original = recovery.probe

        async def inject():
            healthy = await original()
            if healthy and not getattr(inject, "done", False):
                fault()
                inject.done = True
            return healthy

        recovery.probe = inject
    for index in range(3):
        fault()
        time.sleep(16)
        worker.process(rid)
        result = detector.latest(db, rid, [detector.SUCCESS, detector.FAILURE]).details
        print("cycle", index, result["error"], result["result"] and result["result"]["state"])
        assert result["result"]["state"] == "detected"
        if index < 2:
            assert db.scalar(select(RemediationExecution)) is None
    row = db.scalars(select(RemediationExecution)).one()
    print(row.state, row.result, len(row.health.get("samples", [])))
    incident = db.get(Incident, UUID(result["result"]["incident_id"]))
    if fail:
        assert row.state == "FAILED" and row.result["code"] == "post_restart_http_errors"
        assert incident.severity.value == "critical"
    else:
        assert row.state == "SUCCEEDED" and row.health["recovery_claimed"]
        assert incident.status.value == "acknowledged"
    assert asyncio.run(policy.consider(db, user, resource, s)) is None
    deny()
    assert db.scalars(select(RemediationExecution)).one().id == row.id
    assert db.scalar(select(AuditLog).where(AuditLog.action == "autonomous_admitted"))
    print("PASS automatic outcome, audit, duplicate suppression and budget")

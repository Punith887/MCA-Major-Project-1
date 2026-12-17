"""Disposable network only. Exercise actual API policy, PostgreSQL and broker."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import time
from threading import Barrier
from uuid import UUID, uuid4

import httpx
from fastapi import HTTPException
from sqlalchemy import select

from app.core.config import get_settings
from app.database.connection import SessionLocal
from app.models import AuditLog, Incident, InfrastructureResource, Project, User
from app.models.user import UserRole
from app.models.incident import IncidentSeverity
from app.models.remediation import RemediationExecution
from app.schemas.remediation import ProposalCreate, Decision, Execute
from app.services import remediation_service as service

s = get_settings()
assert s.environment == "test" and s.database_url == "postgresql+psycopg://test@db/test"
binding = json.loads(Path("/fixtures/binding").read_text())
assert re.fullmatch("phase12-[a-f0-9]{12}", binding["compose_project"])
project, rid, runtime = UUID(binding["project_id"]), UUID(binding["resource_id"]), binding["runtime_id"]
assert rid == s.remediation_resource_id and runtime == s.remediation_runtime_id
base = "http://restart-broker:8100/v1/minishop/"
auth = {"Authorization": "Bearer " + s.remediation_restart_token.get_secret_value()}


def path(runtime_id):
    return base + f"restart/{project}/{rid}/{runtime_id}/{uuid4()}/{int(time.time())+12}"


assert httpx.post(path(runtime)).status_code == 401
assert httpx.post(base + "exec", headers=auth).status_code == 405
assert httpx.post(path("f"*64), headers=auth).status_code == 409
assert httpx.post(path(runtime), headers=auth).status_code == 409  # STOP sentinel
print("PASS unauthorized, arbitrary action, stale binding, emergency stop", flush=True)
Path("/control/STOP").unlink()
with SessionLocal() as db:
    op = User(full_name="Operator", email="operator@example.invalid", hashed_password="disabled", role=UserRole.DEVOPS_ENGINEER)
    p = Project(id=project, name="Isolated", owner=op)
    resource = InfrastructureResource(project=p, id=rid, resource_type="docker_container", resource_name="minishop:"+runtime)
    incident = Incident(project=p, resource=resource, severity=IncidentSeverity.HIGH, title="Test incident")
    db.add(incident)
    db.commit()
    uid, iid = op.id, incident.id
    def approve(key):
        row = service.create(db, op, ProposalCreate(project_id=project, resource_id=rid, incident_id=iid,
            action="minishop_restart", request_key=key), s)
        return service.decide(db, op, row.id, Decision(decision="approve", reason="Disposable test", expected_version=1), s).id
    pid = approve("approved-test")

barrier = Barrier(2)
def attempt(index):
    with SessionLocal() as db:
        actor = db.get(User, uid)
        barrier.wait(timeout=8)
        try:
            result = asyncio.run(service.execute(db, actor, pid, Execute(expected_version=2,
                request_key=f"execution-{index}", dry_run=False), s))
            print(result.state, result.result, len(result.health.get("samples", [])), flush=True)
            return result.state
        except HTTPException as exc:
            return str(exc.status_code)

with ThreadPoolExecutor(2) as pool:
    assert sorted(pool.map(attempt, [1, 2])) == ["409", "SUCCEEDED"]
with SessionLocal() as db:
    op = db.get(User, uid)
    row = db.scalars(select(RemediationExecution)).one()
    assert row.health["recovery_claimed"] and row.health["started_at"] > row.health["previous_started_at"]
    points = row.health["samples"]
    assert len(points) >= 3 and points[-1]["sample_time"] - points[0]["sample_time"] >= 15
    assert db.get(Incident, iid).status.value == "acknowledged"
    assert {"recovery_verified", "remediation_runtime_rebound", "remediation_finished"} <= set(db.scalars(select(AuditLog.action)))
    again = asyncio.run(service.execute(db, op, pid, Execute(expected_version=2, request_key=row.request_key, dry_run=False), s))
    assert again.id == row.id
    assert httpx.post(path(runtime), headers=auth).status_code == 409
    try:
        asyncio.run(service.execute(db, op, approve("second-plan"), Execute(expected_version=2,
            request_key="second-execution", dry_run=False), s))
    except HTTPException as exc:
        assert exc.status_code == 409 and "cooling" in exc.detail
        db.rollback()
    else:
        raise AssertionError("Cooldown missing")
    print("PASS single dispatch, concurrent admission, epoch rebound, sustained evidence, audit, replay and cooldown")

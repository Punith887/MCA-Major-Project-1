"""Disposable Phase 13 integration. Real probes, scrapes, detector and restart."""
import os
import time
from pathlib import Path
from uuid import UUID
import json
import re
import asyncio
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

s = get_settings()
assert s.environment == "test" and s.database_url == "postgresql+psycopg://test@db/test"
fixture = json.loads(Path("/fixtures/binding").read_text())
assert re.fullmatch("phase12-[a-f0-9]{12}", fixture["compose_project"])
project, rid = UUID(fixture["project_id"]), UUID(fixture["resource_id"])
runtime = fixture["runtime_id"]
assert rid == s.remediation_resource_id and runtime == s.remediation_runtime_id
assert not s.autonomous_recovery_enabled
s.autonomous_recovery_enabled = s.auto_detector_enabled = True
assert os.environ["SCENARIO"] == "auto13c"


class Source(PrometheusClient):
    # Substitute the disposable relay's pinned ID for the host-wide exporter.
    def query_container_metrics(self):
        return [{"service": "minishop", "container_id": runtime}]


def source():
    return Source(s.prometheus_url, timeout_seconds=3)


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

    from threading import Thread
    from app.api.routes.demonstration_mode import fault_control, FaultAction
    from app.services.http_detection_service import detect_http_failure
    from app.models.remediation import RemediationProposal
    from phase13c import record, summary, metrics

    assert s.remediation_cooldown_seconds == 300
    s.minishop_demo_enabled = s.minishop_sustained_demo_enabled = True
    s.minishop_demo_secret_file = "/fixtures/demo"
    s.minishop_demo_resource_id = rid
    assert os.getuid() != 0 and not os.access("/run/minishop-demo", os.W_OK)
    src = source()

    def control(action):
        return fault_control(rid, FaultAction(action=action), user, db, src)

    def mode(name):
        prior = detector.latest(db, rid, ["demonstration_mode"])
        change_mode(db, resource, user, name, prior.id if prior else 0, validate_enable=lambda r: None)

    mode("manual")
    deny()
    for _ in range(30):
        try:
            assert detect_http_failure(db, user, rid, src)["state"] == "baseline"
            break
        except detector.PrometheusError:
            time.sleep(1)
    else:
        raise AssertionError("No initial scrape")
    worker = detector.AutomaticDetector(db.get_bind(), SessionLocal, source)
    if os.environ.get("PAIR_TRIAL") == "1":
        from paired import compare
        compare(db, user, resource, s, worker, src, control, mode, arm, deny)
        raise SystemExit(0)
    events = Path("/tmp/journeys.jsonl")
    thread = Thread(target=record, args=(events,), daemon=True)
    thread.start()
    if os.environ.get("AUDIENCE_DEMO") == "1":
        print("AUDIENCE BASELINE • Manual DevOps • checkout should work", flush=True)
    time.sleep(11)
    assert control("sustain")["armed"]
    started = time.time()
    assert control("probe")["http_status"] == 500
    first = time.time()
    if os.environ.get("AUDIENCE_DEMO") == "1":
        print("AUDIENCE BEFORE • Manual DevOps • actual checkout HTTP 500; try checkout now", flush=True)
    try:
        control("sustain")
    except HTTPException as exc:
        assert exc.status_code == 429
        db.rollback()
    else:
        raise AssertionError("Cooldown bypass")
    for _ in range(4):
        time.sleep(5)
        worker.tick()
        assert control("probe")["http_status"] == 500
    assert not detector.latest(db, rid, [detector.SUCCESS])
    assert not db.scalar(select(RemediationExecution))
    print("PASS manual non-remediation, real sustained 500s, cooldown, private socket")
    mode("aiops")
    assert arm()["enabled"]
    switched = time.time()
    if os.environ.get("AUDIENCE_DEMO") == "1":
        print("AUDIENCE INTELLIGENT AIOPS • one isolated restart authorized; waiting for real evidence", flush=True)
    first_detection = None
    while time.time() - started < 110:
        assert control("probe")["http_status"] == 500
        worker.tick()
        last = detector.latest(db, rid, [detector.SUCCESS, detector.FAILURE])
        if last and last.action == detector.SUCCESS and last.details["result"]["state"] == "detected":
            first_detection = first_detection or last.details["finished_at"]
        row = db.scalar(select(RemediationExecution))
        if row:
            break
        time.sleep(5)
    assert row and row.state == "SUCCEEDED", row.result if row else "No execution"
    assert row.health["started_at"] < started + 120 and row.health["recovery_claimed"]
    assert not control("status")["armed"] and control("probe")["http_status"] == 200
    if os.environ.get("AUDIENCE_DEMO") == "1":
        print("AUDIENCE AFTER • recovery verified • reload, add a product, and complete checkout", flush=True)
    proof = db.get(RemediationProposal, row.proposal_id).policy["autonomous"]
    times = [p["sample_time"] for p in proof["samples"]]
    assert len(times) == 3 and all(0 < b-a <= 30 for a,b in zip(times, times[1:]))
    print("PASS gaps", [b-a for a,b in zip(times, times[1:])], "recovery samples", len(row.health["samples"]))
    deny()
    assert asyncio.run(policy.consider(db, user, resource, s)) is None
    time.sleep(16)
    events.with_suffix(".stop").touch()
    thread.join(7)
    timeline = Path("/tmp/timeline.json")
    timeline.write_text(json.dumps(dict(first_probe_500=first, first_detection=first_detection,
        admitted=row.started_at.timestamp(), new_epoch=row.health["started_at"], verified=row.finished_at.timestamp())))
    report = summary(events, timeline)
    journeys = [json.loads(line) for line in events.read_text().splitlines()]
    report["manual"] = metrics([r for r in journeys if first <= r["at"] < switched])
    report["after_switch_s"] = first_detection - switched
    print(json.dumps(report))
    assert report["manual"]["http_errors"] >= 3 and report["baseline"]["checkout_success"] >= 2
    assert report["recovered"]["checkout_success"] >= 2 and not report["recovered"]["http_errors"]
    assert db.scalars(select(RemediationExecution)).one().id == row.id
    assert db.scalar(select(AuditLog).where(AuditLog.action == "demo_fault_requested"))
    print("PASS one restart, budget, audit and customer recovery")
    # Do not retain any fault or restart authorization for the audience window.
    # Keep the disposable recovered storefront visible briefly, then run.sh cleans up.
    if os.environ.get("AUDIENCE_DEMO") == "1":
        print("AUDIENCE COMPLETE • verified checkout success • isolated shop available for 30 more seconds", flush=True)
        time.sleep(30)

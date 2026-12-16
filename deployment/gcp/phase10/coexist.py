"""Disposable candidate smoke check. No production credentials or Docker access."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
import time
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select, text

if os.environ.get("DATABASE_URL") != "postgresql+psycopg://candidate@db/candidate":
    raise RuntimeError("Disposable candidate DB only")

rid, runtime = uuid4(), "a"*64
key = Path("/tmp/key")
token = Path("/tmp/token")
key.write_text("AQ." + secrets.token_urlsafe(24))
token.write_text(secrets.token_urlsafe(36))
os.environ.update(GEMINI_API_KEY_FILE=str(key), REMEDIATION_BROKER_TOKEN_FILE=str(token),
                  ML_MONITOR_RESOURCE_ID=str(rid), PREDICTIVE_MONITOR_RESOURCE_ID=str(rid),
                  REMEDIATION_RESOURCE_ID=str(rid), REMEDIATION_RUNTIME_ID=runtime,
                  LOG_FILE="/tmp/events.jsonl", LOG_SOURCE_RESOURCES_FILE="/tmp/bindings")
Path("/tmp/bindings").write_text(json.dumps({"minishop": str(rid), "backend": str(uuid4())}))

from ai_engine.anomaly_detector import MetricObservation
from app.core.config import Settings, get_settings
from app.database.connection import SessionLocal
from app.models import User, Project, InfrastructureResource, AuditLog
from app.models.user import UserRole
from app.services.demonstration_mode import change_mode
from app.services.log_service import LokiReader, source_bindings
from app.services.gemini_provider import generate_gemini
from app.services.remediation_executor import BrokerExecutor, ExecutorFailure
from app.api.dependencies import get_current_user
from app.main import app
from fastapi.testclient import TestClient
from broker import Policy

s = get_settings()
assert s.insight_provider == "gemini" and s.insight_timeout_seconds == 15
assert s.gemini_api_key.get_secret_value() == key.read_text()
assert s.ml_monitor_enabled and s.auto_detector_enabled and s.predictive_monitor_enabled
assert s.log_search_enabled and source_bindings(s)["minishop"] == rid
assert not s.minishop_demo_enabled
for raw in ("AQ.", "AQ.a.b", "x"*513):
    key.write_text(raw)
    assert not Settings().gemini_api_key.get_secret_value()
key.write_text(s.gemini_api_key.get_secret_value())

with SessionLocal() as db:
    assert db.scalar(text("select version_num from alembic_version")) == "20261206_0008"
    user = User(full_name="Candidate", email="candidate@example.invalid",
                hashed_password="disabled", role=UserRole.DEVOPS_ENGINEER)
    db.add(user)
    db.flush()
    project = Project(name="Isolated", owner_id=user.id)
    db.add(project)
    db.flush()
    resource = InfrastructureResource(id=rid, project_id=project.id, resource_name="minishop:"+runtime,
                                      resource_type="docker_container", prometheus_job="docker-containers")
    db.add(resource)
    db.add(AuditLog(user_id=user.id, resource_type="infrastructure_resource", resource_id=str(rid),
                    action="predictive_monitor_config", details={"enabled": True}))
    db.flush()
    change_mode(db, resource, user, "aiops", 0, validate_enable=lambda _: None)


class Telemetry:
    def __init__(self, *args, **kwargs):
        pass

    def query_container_metrics(self):
        return [dict(service="minishop", container_id=runtime, memory_limit_bytes=2**28)]

    def query_container_history(self, name, lookback_minutes):
        assert name == resource.resource_name
        now = datetime.now(timezone.utc) - timedelta(seconds=2)
        return [MetricObservation(now - timedelta(minutes=59-i),
                 dict(cpu_cores=.1 + .001*(i % 9), memory_bytes=(32+i % 7)*2**20)) for i in range(60)]

    def _get_json(self, path, params):
        labels = dict(job="docker-containers", project="mca-major-project-1", service="minishop", id=runtime)
        return {"data": {"resultType": "vector", "result": [{"metric": labels, "value": [time.time(), 2**28]}]}}

    def query_minishop_http(self):
        return dict(container_id=runtime, sample_time=time.time(), process_start=1, counter=0)

    def close(self):
        pass


async def adapters():
    def gemini(req):
        assert req.url.host == "generativelanguage.googleapis.com"
        assert req.headers["x-goog-api-key"] == key.read_text()
        return httpx.Response(200, json={"candidates": [{"finishReason": "STOP",
            "content": {"role": "model", "parts": [{"text": "{}"}]}}]})
    assert await generate_gemini([], s, transport=httpx.MockTransport(gemini)) == "{}"
    binding = dict(project_id=str(project.id), resource_id=str(rid), runtime_id=runtime,
                   compose_project="mca-major-project-1", service="minishop")
    policy = Policy(token.read_text(), binding, upstream=lambda *_: dict(id=runtime,
        project=binding["compose_project"], service="minishop", state="running", health="healthy"))
    def broker(req):
        code, body = policy.handle(req.method, req.url.raw_path.decode(), req.headers["authorization"])
        return httpx.Response(code, json=body)
    executor = BrokerExecutor(s, transport=httpx.MockTransport(broker))
    assert (await executor.inspect(rid, runtime))["healthy"]
    try:
        await executor.restart(rid, runtime, uuid4())
    except ExecutorFailure as exc:
        assert exc.code == "actual_restart_disabled"
    else:
        raise AssertionError("restart guard")
    print("PASS Gemini SDK mock, broker policy, restart guard")


app.dependency_overrides[get_current_user] = lambda: user
with patch("app.services.prometheus_service.PrometheusClient", Telemetry), TestClient(app) as client:
    assert client.get("/api/health").json()["database"] == "connected"
    asyncio.run(adapters())
    expected = {name+"_monitor_success" for name in ("http", "predictive", "ml")}
    for _ in range(40):
        with SessionLocal() as db:
            events = list(db.scalars(select(AuditLog).where(AuditLog.resource_id == str(rid))))
        if expected <= {e.action for e in events}:
            break
        time.sleep(.25)
    else:
        raise AssertionError([(e.action, e.details.get("error")) for e in events])
    assert not any(e.action.endswith("_failure") for e in events)
    status = client.get(f"/api/monitoring/resources/{rid}/demonstration-mode").json()
    assert status["requested_mode"] == "aiops" and status["effective_state"] == "active"
    assert not status["recovery_available"]
    print("PASS HTTP, prediction, ML, mode API")
    lines = Path(s.log_file).read_text().splitlines()
    line = next(line for line in lines if "ML detection completed" in line)
    with httpx.Client(base_url=s.loki_url, trust_env=False) as logs:
        for _ in range(60):
            if logs.get("/ready").status_code == 200:
                break
            time.sleep(1)
        logs.post("/loki/api/v1/push", json={"streams": [{"stream": {"source": "backend"},
                  "values": [[str(time.time_ns()), line]]}]}).raise_for_status()
    end = datetime.now(timezone.utc)
    result = LokiReader(s.loki_url, streams=s.log_source_streams).search("backend", end-timedelta(minutes=1), end)
    assert result["events"] and not result["invalid_entries"]
    print("PASS Loki round trip, backend cgroup peak MiB", int(Path("/sys/fs/cgroup/memory.peak").read_text())/2**20)

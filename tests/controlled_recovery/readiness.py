"""Read-only Phase 13C barrier. Run from stdin inside the deployed backend."""
import sys
import time
from datetime import datetime
from uuid import UUID

import httpx
from sqlalchemy import select, text

from app.core.config import get_settings
from app.database.connection import SessionLocal
from app.models import InfrastructureResource, Project
from app.models.remediation import RemediationExecution
from app.services import automatic_detection as http, automatic_ml as ml, automatic_prediction as pred
from app.services.autonomous_recovery import status, POLICY
from app.services.demonstration_fault import demo_request
from app.services.demonstration_mode import mode_status
from app.services.http_detection_service import CHECKPOINT
from app.services.log_service import source_bindings
from app.services.monitoring_lifecycle import require_current_runtime
from app.services.prometheus_service import PrometheusClient, PrometheusError

JOBS = {"aiops-backend", "docker-containers", "minishop", "node-exporter", "prometheus"}


class Pending(Exception):
    pass


class AwaitScrape(Pending):
    pass


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def scrape_round(rows, after, now):
    if len(rows) != 5 or {r["labels"]["job"] for r in rows} != JOBS:
        raise Pending("target inventory")
    result = {}
    for row in rows:
        job = row["labels"]["job"]
        stamp = datetime.fromisoformat(row["lastScrape"].replace("Z", "+00:00")).timestamp()
        if (row["health"] != "up" or row["lastError"]
                or not 0 <= now - stamp <= 30):
            raise Pending(job)
        result[job] = stamp
    if any(result[job] <= after[job] for job in JOBS):
        raise AwaitScrape("new scrape timestamps")
    return result


def workers(db, s, rid, boot):
    ages = {}
    for label, service, limit in (("HTTP", http, 45), ("prediction", pred, 360), ("ML", ml, 960)):
        row = http.latest(db, rid, [service.SUCCESS, service.FAILURE])
        if not row or row.action != service.SUCCESS or row.details["started_at"] < boot:
            raise Pending(label + " post-start success")
        age = time.time() - row.details["finished_at"]
        if label == "ML" and not row.details.get("anomalies_created"):
            limit = 360
        if not 0 <= age <= limit:
            raise Pending(label + " age")
        ages[label] = round(age, 1)
    return ages


def verify(s, client, source, rid, runtime, backend, boot, prepared):
    require(s.remediation_resource_id == s.predictive_monitor_resource_id ==
            s.ml_monitor_resource_id == s.minishop_demo_resource_id == rid, "resource drift")
    require(s.remediation_runtime_id == runtime and s.remediation_cooldown_seconds == 300,
            "runtime or cooldown drift")
    require(s.ml_monitor_enabled and s.auto_detector_enabled and s.predictive_monitor_enabled,
            "worker disabled")
    require(all(flag == prepared for flag in (
        s.minishop_demo_enabled, s.minishop_sustained_demo_enabled, s.autonomous_recovery_enabled,
        s.remediation_restart_enabled, not s.remediation_emergency_disabled,
        not s.minishop_demo_emergency_disabled)), "unexpected switches")
    require(not demo_request(s, "status")["armed"], "fault armed")
    for url in ("http://minishop:8010/health", "http://minishop:8010/api/checkout/health"):
        require(client.get(url).raise_for_status().json() == {"status": "ok"}, "MiniShop unhealthy")
    logs = source_bindings(s)
    require(logs["minishop"] == rid, "log resource drift")
    with SessionLocal() as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        shop = db.get(InfrastructureResource, rid)
        require(shop.resource_name == "minishop:" + runtime and
                db.get(InfrastructureResource, logs["backend"]).resource_name == "backend:" + backend,
                "database runtime drift")
        owner = db.get(Project, shop.project_id).owner_id
        identity = ml.binding(db, rid)
        require(identity and identity[1] == owner and pred.preferences(db, rid, owner)["enabled"],
                "owner, mode or worker binding")
        require(http.preferences(db, rid) == {"enabled": True, "interval_seconds": 15}, "HTTP interval")
        grant = http.latest(db, shop.project_id, [POLICY])
        require(not grant or not grant.details.get("enabled"), "outstanding grant")
        require(not db.scalar(select(RemediationExecution.id).where(
            RemediationExecution.state == "RUNNING").limit(1)), "execution in progress")
        preview = s.model_copy(update={"autonomous_recovery_enabled": True,
            "remediation_restart_enabled": True, "remediation_emergency_disabled": False})
        policy = status(db, shop.project_id, preview)
        require(policy["available"] and not policy["enabled"], "owner grant unavailable or budget spent")
        ages = workers(db, s, rid, boot)
        mode = mode_status(db, shop, True)
        require(mode["effective_state"] == "active" and not mode["configuration_conflict"], "mode")
        require_current_runtime(shop.resource_name, source)
        containers = source.query_container_metrics()
        if [c["container_id"] for c in containers if c["service"] == "backend"] != [backend]:
            raise Pending("backend discovery")
        sample = source.query_minishop_http()
        checkpoint = http.latest(db, rid, [CHECKPOINT])
        require(sample["container_id"] == runtime and sample["counter"] == 0 and checkpoint and
                checkpoint.details["process_start"] == sample["process_start"], "HTTP epoch or counter")
        return ages


def main():
    rid, runtime, backend, started, stage, wait = sys.argv[1:]
    require(stage in ("off", "prepared"), "invalid stage")
    boot = datetime.fromisoformat(started.replace("Z", "+00:00")).timestamp()
    # Cold boots need 29 minutes of history plus the next prediction cycle.
    limit = 2400 if stage == "off" else 1020
    deadline = time.monotonic() + min(limit, int(wait))
    s = get_settings()
    source = PrometheusClient(s.prometheus_url, timeout_seconds=4)
    after = None
    previous = None
    unhealthy_since = None
    with httpx.Client(timeout=4, trust_env=False) as client:
        def targets():
            return client.get(s.prometheus_url + "/api/v1/targets").raise_for_status().json()["data"]["activeTargets"]

        def health():
            h = client.get("http://127.0.0.1:8000/api/health").raise_for_status().json()
            if h.get("status") != "ok" or h.get("database") != "connected":
                raise Pending("backend health")

        while time.monotonic() < deadline:
            try:
                health()
                if after is None:
                    after = {job: time.time() for job in JOBS}
                    first = False
                stamps = scrape_round(targets(), after, time.time())
                if not first:
                    first = True
                    after = stamps
                    print("First fresh round 5/5", flush=True)
                    continue
                ages = verify(s, client, source, UUID(rid), runtime, backend, boot, stage == "prepared")
                health()
                final = scrape_round(targets(), after, time.time())
                require(time.monotonic() < deadline, "readiness expired")
                print("READY", stage, "5/5 twice, worker ages (s)", ages, "scrapes", final, flush=True)
                return
            except (Pending, httpx.HTTPError, PrometheusError) as exc:
                reason = str(exc) if isinstance(exc, Pending) else type(exc).__name__
                if reason.endswith("post-start success") or reason.endswith("age"):
                    unhealthy_since = None
                else:
                    unhealthy_since = unhealthy_since or time.monotonic()
                    require(time.monotonic() - unhealthy_since < 120, "persistent health failure")
                    if not isinstance(exc, AwaitScrape):
                        after = None
                if previous != reason:
                    print("Waiting for", reason, flush=True)
                    previous = reason
                time.sleep(5)
    raise SystemExit("Readiness deadline exceeded")


if __name__ == "__main__":
    main()

"""Two fixed-window trials inside the guarded, disposable auto13c fixture only."""
import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Thread
from uuid import uuid4, UUID

import httpx
from sqlalchemy import select

from app.models import AuditLog
from app.models.knowledge import KnowledgeArticle
from app.models.remediation import RemediationExecution, RemediationProposal
from app.services import automatic_detection as detector, log_service, recovery
from app.services.http_detection_service import detect_http_failure
from app.services.incident_service import resolve_incident
from phase13c import metrics


def traffic(rows, path):
    start = time.monotonic()
    with path.open("a", buffering=1) as out, httpx.Client(base_url="http://minishop:8010",
            headers={"X-MiniShop-Request":"1"}, trust_env=False, timeout=1.5) as client:
        for cycle in range(23):
            time.sleep(max(0, start+1+5*cycle-time.monotonic()))
            for route, body in (("cart/add",{"product_id":"watch","quantity":1}), ("checkout",None)):
                row = dict(route=route, cycle=cycle, at=time.time(), status=None, ok=False)
                before = time.monotonic()
                try:
                    response = client.post("/api/"+route, json=body)
                    row["status"] = response.status_code
                    row["ok"] = response.status_code == 200 and (
                        route != "checkout" or response.json().get("simulated") is True)
                except (httpx.HTTPError, ValueError, AttributeError):
                    pass
                row["ms"] = round(1000*(time.monotonic()-before), 3)
                rows.append(row)
                print(json.dumps(dict(timestamp=datetime.fromtimestamp(row["at"], timezone.utc).isoformat(),
                    event_id=uuid4().hex, service="minishop", status_code=row["status"],
                    message="Observed "+route, level="INFO" if row["ok"] else "ERROR")), file=out)
                if not row["ok"]:
                    client.cookies.clear()
                    break


def compare(db, user, resource, settings, worker, source, control, mode, arm, deny):
    from app.models.user import UserRole
    assert settings.environment == "test"
    # The shared-log reader requires an admin in this disposable database.
    user.role = UserRole.ADMIN
    rid, project = resource.id, resource.project_id
    db.add(KnowledgeArticle(project_id=project, title="HTTP 500 checkout investigation",
        symptoms="HTTP server errors on checkout", causes="Check the probe and process epoch",
        recommended_actions="Compare checkout failures with the current HTTP counter.", created_by_id=user.id))
    db.commit()
    settings.automatic_investigation_enabled = True
    settings.log_search_enabled = True
    settings.log_reader_mode = "file"
    settings.log_source_resources = {"minishop": rid}
    batch = str(uuid4())
    for name in ("manual", "aiops"):
        path = Path("/tmp/"+name+".jsonl")
        log_service.FILE_PATHS["minishop"] = path
        if name == "aiops":
            mode(name)
            worker.tick()
            assert arm()["enabled"]
        assert not control("status")["armed"] and asyncio.run(recovery.probe())
        assert control("sustain")["armed"]
        assert control("probe")["http_status"] == 500
        first = time.time()
        print("Confirmed", name, first, flush=True)
        rows = []
        thread = Thread(target=traffic, args=(rows,path), daemon=True)
        thread.start()
        incident = None
        execution = None
        if name == "manual":
            time.sleep(20)
            result = detect_http_failure(db,user,rid,source)
            assert result["state"] == "detected"
            detected = time.time()
            incident = result["incident_id"]
            assert not control("stop")["armed"]
            action = time.time()
            checks = []
            while time.time()-first < 96:
                time.sleep(5)
                sample = source.query_minishop_scrape()
                assert asyncio.run(recovery.probe())
                if sample["sample_time"] > action and (not checks or sample["sample_time"] > checks[-1]["sample_time"]):
                    checks.append(sample)
                if len(checks) >= 3:
                    break
            assert len(checks) >= 3 and len({x["counter"] for x in checks}) == 1
            assert len({x["process_start"] for x in checks}) == 1
            verified = time.time()
            resolve_incident(db,UUID(incident),user)
            assert not db.scalar(select(RemediationExecution))
        else:
            while time.time()-first < 110:
                time.sleep(5)
                assert control("probe")["http_status"] == 500
                worker.tick()
                last = detector.latest(db, rid, [detector.SUCCESS])
                if not incident and last and last.details["result"].get("incident_id"):
                    incident = last.details["result"]["incident_id"]
                    detected = last.details["finished_at"]
                execution = db.scalar(select(RemediationExecution))
                if execution:
                    break
            assert execution and execution.state == "SUCCEEDED", execution.result if execution else "No execution"
            assert execution.health["recovery_claimed"] and execution.health["started_at"] < first+120
            checks = execution.health["samples"]
            proof = db.get(RemediationProposal, execution.proposal_id).policy["autonomous"]
            assert len(proof["samples"]) == 3 and len(checks) >= 3
            verified = execution.finished_at.timestamp()
            deny()
        thread.join(120)
        assert not thread.is_alive() and not control("status")["armed"]
        assert control("probe")["http_status"] == 200 and asyncio.run(recovery.probe())
        attempts = [r for r in rows if r["route"]=="cart/add"]
        ok = {r["cycle"] for r in rows if r["route"]=="checkout" and r["ok"]}
        assert len(attempts) == 23 and 0 not in ok and {20,21,22} <= ok
        restored = 1+max(r["cycle"] for r in attempts if r["cycle"] not in ok)
        evidence = dict(batch=batch, mode=name, first_probe_500=first, detected=detected,
            verified=verified, detection_s=detected-first, recovery_s=verified-detected,
            downtime_s=attempts[restored]["at"]-attempts[0]["at"], incident=incident,
            interventions=["detect","stop","resolve"] if name=="manual" else [],
            execution=str(execution.id) if execution else None, samples=checks, **metrics(rows))
        assert 0 <= evidence["detection_s"] and evidence["recovery_s"] > 0
        entry = AuditLog(user_id=user.id,action="comparison_trial",resource_type="project",
            resource_id=str(project), details={**evidence,"traffic":rows,"outcome":"verified",
            "actor_name":"Isolated trial controller"})
        db.add(entry)
        db.commit()
        print("TRIAL", json.dumps(dict(id=entry.id, **evidence)),flush=True)
    investigation = db.scalar(select(AuditLog).where(AuditLog.action=="investigation_completed"))
    assert investigation and investigation.details["articles"] and investigation.details["logs"]["errors"] > 0
    print("INVESTIGATION",json.dumps(investigation.details), flush=True)

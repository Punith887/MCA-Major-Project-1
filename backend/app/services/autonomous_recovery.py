"""One durable owner grant per restart. Only scheduled HTTP deltas qualify."""
from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from app.models import AuditLog, Incident, InfrastructureResource
from app.models.incident import IncidentStatus
from app.models.remediation import RemediationControl, RemediationExecution, RemediationProposal
from app.schemas.remediation import Execute, ProposalCreate, Strict
from app.services import remediation_service as ops
from app.services.automatic_detection import CONFIG, SUCCESS, FAILURE, latest
from app.services.automatic_ml import binding
from app.services.http_detection_service import CHECKPOINT
from app.services.remediation_executor import ExecutorFailure
from app.services.remediation_policy import current_row, restart_enabled, utc

POLICY = "autonomous_policy"


class PolicyWrite(Strict):
    enabled: bool = Field(strict=True)
    expected_revision: int = Field(strict=True, ge=0)
    resource_id: UUID


def status(db, project_id, settings):
    grant = latest(db, project_id, [POLICY])
    rid = settings.remediation_resource_id
    resource = db.get(InfrastructureResource, rid) if rid else None
    result = {"revision": grant.id if grant else 0, "enabled": False, "available": False,
              "resource_id": None, "reason": "Restart, detector and autonomous deployment switches required"}
    if not resource or resource.project_id != project_id:
        return result
    result["resource_id"] = str(rid)
    control = db.get(RemediationControl, project_id)
    if settings.remediation_emergency_disabled or (control and control.disabled):
        return dict(result, reason="Emergency stop")
    if not (settings.autonomous_recovery_enabled and settings.auto_detector_enabled
            and restart_enabled(settings) and db.get_bind().dialect.name == "postgresql"):
        return result
    identity = binding(db, rid)
    if not identity or identity[0] != "minishop:" + settings.remediation_runtime_id:
        return dict(result, reason="Current Intelligent AIOps binding required")
    recent = db.scalar(select(RemediationExecution).join(RemediationProposal).where(
        RemediationProposal.resource_id == rid, RemediationExecution.mode == "restart",
        RemediationExecution.started_at >= ops.now() - timedelta(hours=1)).limit(1))
    if recent:
        return dict(result, reason="Hourly restart budget spent")
    enabled = bool(grant and grant.details.get("enabled") and grant.user_id == identity[1]
                   and grant.details["mode"] == identity[2] and grant.details["runtime"] == identity[0]
                   and grant.details["resource_id"] == str(rid))
    return dict(result, enabled=enabled, available=True, mode=identity[2],
                reason="Watching for sustained HTTP failures" if enabled else "Owner opt-in required")


def configure(db, user, project_id, payload, settings):
    ops.owned_project(db, user, project_id)
    if not db.get(RemediationControl, project_id):
        db.add(RemediationControl(project_id=project_id, disabled=False, version=1))
        db.flush()
    ops.interlock(db, project_id, settings, allow_disabled=not payload.enabled)
    resource = current_row(db, InfrastructureResource, payload.resource_id)
    state = status(db, project_id, settings)
    if not resource or resource.project_id != project_id or state["revision"] != payload.expected_revision:
        raise HTTPException(409, "Policy or resource changed.")
    if payload.enabled and (not state["available"] or state["resource_id"] != str(resource.id)):
        raise HTTPException(409, state["reason"])
    ops.audit(db, user, POLICY, project_id, {"enabled": payload.enabled, "mode": state.get("mode"),
              "resource_id": str(resource.id), "runtime": resource.resource_name})
    db.commit()
    return status(db, project_id, settings)


def evidence(db, rid, revision, runtime):
    config = latest(db, rid, [CONFIG])
    rows = list(db.scalars(select(AuditLog).where(AuditLog.resource_id == str(rid),
        AuditLog.action.in_([SUCCESS, FAILURE]), AuditLog.id > revision)
        .order_by(AuditLog.id.desc()).limit(3)))
    if len(rows) != 3 or any(r.action != SUCCESS or r.details["config_revision"] != config.id for r in rows):
        return None
    points = [r.details["result"] for r in reversed(rows)]
    if any(p["state"] != "detected" or p["errors_detected"] < 1 or p["container_id"] != runtime
           or p["process_start"] != points[0]["process_start"] for p in points):
        return None
    last = points[-1]
    checkpoint = latest(db, rid, [CHECKPOINT])
    interval = config.details["interval_seconds"]
    grant = db.get(AuditLog, revision)
    if (not checkpoint or checkpoint.details["incident_id"] != last["incident_id"]
            or points[0]["sample_time"] <= utc(grant.created_at).timestamp()
            or last["sample_time"] - points[0]["sample_time"] < 15
            or not 0 <= ops.now().timestamp() - last["sample_time"] <= 45
            or any(not 0 < b["sample_time"] - a["sample_time"] <= interval + 15
                   or b["counter"] <= a["counter"] for a, b in zip(points, points[1:]))):
        return None
    incident = current_row(db, Incident, UUID(last["incident_id"]))
    if not incident or incident.status != IncidentStatus.OPEN:
        return None
    return {"revision": revision, "cycles": [r.id for r in rows], "samples": points,
            "process_start": last["process_start"], "incident": last["incident_id"]}


def recheck(db, user, proposal, settings):
    grant = latest(db, proposal.project_id, [POLICY])
    identity = binding(db, proposal.resource_id, lock=True)
    proof = proposal.policy["autonomous"]
    if (not grant or grant.user_id != user.id or grant.details.get("consumed_by") != str(proposal.id)
            or not identity or identity[2] != grant.details["mode"]
            or proposal.action != "minishop_restart"
            or evidence(db, proposal.resource_id, proof["revision"], proposal.runtime_id) != proof):
        raise ExecutorFailure("autonomous_authorization_changed")


async def consider(db, user, resource, settings):
    project_id, rid = resource.project_id, resource.id
    grant = latest(db, project_id, [POLICY])
    if not grant or not grant.details["enabled"] or grant.user_id != user.id:
        return
    try:
        ops.interlock(db, project_id, settings)
        current_row(db, InfrastructureResource, rid)
        state = status(db, project_id, settings)
        if not state["enabled"] or state["revision"] != grant.id or str(rid) != state["resource_id"]:
            return
        proof = evidence(db, rid, grant.id, settings.remediation_runtime_id)
        if not proof:
            return
        key = "autonomous-" + proof["incident"]
        proposal = ops.create(db, user, ProposalCreate(project_id=project_id, resource_id=rid,
            incident_id=proof["incident"], action="minishop_restart", request_key=key), settings, staged=True)
        proposal.policy = {**proposal.policy, "autonomous": proof}
        proposal.state, proposal.decided_by_id = "APPROVED", user.id
        proposal.decision_reason = "One-shot owner policy"
        ops.audit(db, user, "autonomous_admitted", proposal.id, proof)
        # Consume atomically with the execution claim. Keep the original revision for preflight.
        ops.audit(db, user, POLICY, project_id, {**grant.details, "enabled": False, "consumed_by": str(proposal.id)})
        db.flush()
        return await ops.execute(db, user, proposal.id, Execute(expected_version=1,
            request_key=key, dry_run=False), settings)
    except HTTPException as exc:
        db.rollback()
        ops.audit(db, user, "autonomous_denied", project_id, {"reason": exc.detail})
        db.commit()
    finally:
        db.rollback()

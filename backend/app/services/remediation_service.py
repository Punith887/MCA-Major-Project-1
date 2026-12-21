"""CAS transitions + unique execution + resource admission, committed before any I/O."""
import asyncio
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
from fastapi import HTTPException
from sqlalchemy import select, update

from app.models import AuditLog, Project, Incident, User
from app.models.incident import IncidentSeverity, IncidentStatus
from app.models.user import UserRole
from app.services.recovery import recover
from app.models.remediation import RemediationControl, RemediationExecution, RemediationProposal, RemediationResourceGuard
from app.services.remediation_executor import BrokerExecutor, ExecutorFailure
from app.services.remediation_policy import evaluate, utc, restart_enabled, current_row


def now():
    return datetime.now(timezone.utc)


def owned_project(db, user, project_id):
    if db.scalar(select(Project.id).where(Project.id == project_id, Project.owner_id == user.id)) is None:
        raise HTTPException(404, "Project not found.")


def owned_proposal(db, user, proposal_id):
    row = db.scalar(select(RemediationProposal).join(Project).where(
        RemediationProposal.id == proposal_id, Project.owner_id == user.id).execution_options(populate_existing=True))
    if row is None:
        raise HTTPException(404, "Proposal not found.")
    return row


def audit(db, user, action, proposal_id, details):
    db.add(AuditLog(user_id=user.id, action=action, resource_type="remediation",
                    resource_id=str(proposal_id), details=details))


def interlock(db, project_id, settings, *, allow_disabled=False):
    # A no-op UPDATE obtains a transactional row lock on PostgreSQL and SQLite.
    # All admissions and emergency switch writes serialize on this same row.
    db.execute(update(RemediationControl).where(RemediationControl.project_id == project_id)
               .values(version=RemediationControl.version))
    control = db.get(RemediationControl, project_id, populate_existing=True)
    if not control:
        raise HTTPException(409, "Create a proposal before changing project controls.")
    if not allow_disabled and (control.disabled or settings.remediation_emergency_disabled):
        raise HTTPException(409, "Emergency disable is active.")
    return control


def create(db, user, payload, settings, *, staged=False):
    owned_project(db, user, payload.project_id)
    prior = db.scalar(select(RemediationProposal).where(RemediationProposal.project_id == payload.project_id,
                                                       RemediationProposal.request_key == payload.request_key))
    if prior:
        if staged:
            raise HTTPException(409, "Already proposed.")
        if any(getattr(prior, key) != getattr(payload, key) for key in (
            "resource_id", "incident_id", "predictive_alert_id", "knowledge_article_id", "action")):
            raise HTTPException(409, "Idempotency key already used for a different proposal.")
        return prior
    # Uniqueness constraints also protect simultaneous first-use initialization.
    if not db.get(RemediationControl, payload.project_id):
        db.add(RemediationControl(project_id=payload.project_id, disabled=False, version=1))
    db.flush()
    interlock(db, payload.project_id, settings)
    runtime, evidence, policy = evaluate(db, payload, settings)
    if not db.get(RemediationResourceGuard, payload.resource_id):
        db.add(RemediationResourceGuard(resource_id=payload.resource_id, cooldown_until=now()))
    db.flush()
    proposal = RemediationProposal(**payload.model_dump(), runtime_id=runtime, evidence=evidence,
        policy=policy, created_by_id=user.id, state="PENDING", version=1, expires_at=now() + timedelta(minutes=15))
    db.add(proposal)
    db.flush()
    audit(db, user, "remediation_proposed", proposal.id, {"project_id": str(payload.project_id), "action": payload.action})
    if staged:
        return proposal
    db.commit()
    db.refresh(proposal)
    return proposal


def validate_current(db, proposal, settings):
    if utc(proposal.expires_at) <= now():
        raise HTTPException(409, "Proposal expired; create a new proposal.")
    runtime, evidence, _ = evaluate(db, proposal, settings)
    if runtime != proposal.runtime_id or evidence != proposal.evidence:
        raise HTTPException(409, "Evidence or identity changed; create a new proposal.")


def decide(db, user, proposal_id, payload, settings):
    proposal = owned_proposal(db, user, proposal_id)
    interlock(db, proposal.project_id, settings, allow_disabled=payload.decision != "approve")
    target = {"approve": "APPROVED", "reject": "REJECTED", "cancel": "CANCELLED"}[payload.decision]
    allowed = ["PENDING", "APPROVED"] if target == "CANCELLED" else ["PENDING"]
    if payload.decision == "approve":
        validate_current(db, proposal, settings)
    changed = db.execute(update(RemediationProposal).where(RemediationProposal.id == proposal_id,
        RemediationProposal.state.in_(allowed), RemediationProposal.version == payload.expected_version)
        .values(state=target, version=RemediationProposal.version + 1, decided_by_id=user.id, decision_reason=payload.reason))
    if changed.rowcount != 1:
        raise HTTPException(409, "Proposal state or version changed.")
    audit(db, user, "remediation_" + payload.decision, proposal.id, {"state": target, "reason": payload.reason})
    db.commit()
    db.refresh(proposal)
    return proposal


def set_control(db, user, project_id, payload, settings):
    owned_project(db, user, project_id)
    if not payload.disabled:
        from app.services.project_preferences import preferences
        db.get(RemediationControl, project_id, with_for_update=True, populate_existing=True)
        if preferences(db, project_id)[1].lock_stop:
            raise HTTPException(409, "Project policy locks emergency STOP.")
    # Permit disabling before the first proposal exists.
    if not db.get(RemediationControl, project_id):
        if payload.expected_version != 0:
            raise HTTPException(409, "Control version changed.")
        db.add(RemediationControl(project_id=project_id, disabled=payload.disabled, version=1))
        db.flush()
    else:
        changed = db.execute(update(RemediationControl).where(RemediationControl.project_id == project_id,
            RemediationControl.version == payload.expected_version).values(disabled=payload.disabled,
            version=RemediationControl.version + 1))
        if changed.rowcount != 1:
            raise HTTPException(409, "Control version changed.")
    if payload.disabled:
        audit(db, user, "autonomous_policy", project_id, {"enabled": False})
        # Sticky cancellation: clearing the stop later cannot revive an in-flight request.
        # An accepted Docker operation cannot be recalled. Keep its effect unknown.
        running = list(db.execute(select(RemediationExecution, RemediationProposal).join(RemediationProposal).where(
            RemediationProposal.project_id == project_id, RemediationExecution.state == "RUNNING")).all())
        for execution, proposal in running:
            if execution.mode == "restart":
                finish(db, user, proposal, execution.id, "CANCELLED", {}, execution.health, settings, commit=False)
                continue
            db.execute(update(RemediationExecution).where(RemediationExecution.id == execution.id,
                RemediationExecution.state == "RUNNING").values(state="CANCELLED", finished_at=now(),
                result={"code": "emergency_disabled", "infrastructure_changed": False}, health={"status": "not_verified"}))
            db.execute(update(RemediationProposal).where(RemediationProposal.id == proposal.id,
                RemediationProposal.state == "RUNNING").values(state="CANCELLED", version=RemediationProposal.version + 1))
            db.execute(update(RemediationResourceGuard).where(RemediationResourceGuard.resource_id == proposal.resource_id,
                RemediationResourceGuard.active_execution_id == execution.id).values(active_execution_id=None,
                cooldown_until=now() + timedelta(seconds=settings.remediation_timeout_seconds + settings.remediation_cooldown_seconds)))
            audit(db, user, "remediation_finished", proposal.id, {"execution_id": str(execution.id),
                "state": "CANCELLED", "code": "emergency_disabled", "infrastructure_changed": False})
        rows = list(db.scalars(select(RemediationProposal).where(RemediationProposal.project_id == project_id,
            RemediationProposal.state.in_(["PENDING", "APPROVED"]))))
        for row in rows:
            db.execute(update(RemediationProposal).where(RemediationProposal.id == row.id,
                RemediationProposal.state.in_(["PENDING", "APPROVED"])).values(state="CANCELLED", version=RemediationProposal.version + 1))
            audit(db, user, "remediation_cancel", row.id, {"reason": "emergency_disabled"})
    audit(db, user, "remediation_control_changed", project_id, {"disabled": payload.disabled})
    db.commit()
    return control_read(db, project_id, settings)


def control_read(db, project_id, settings):
    row = db.get(RemediationControl, project_id, populate_existing=True)
    from app.services.autonomous_recovery import status
    return {"autonomy": status(db, project_id, settings), "disabled": bool(row and row.disabled), "version": row.version if row else 0,
        "effective_disabled": settings.remediation_emergency_disabled or bool(row and row.disabled),
        "readonly_enabled": settings.remediation_readonly_enabled, "actual_restart_enabled": restart_enabled(settings) and not settings.remediation_emergency_disabled and not bool(row and row.disabled)}


def lifecycle(db, user, proposal, execution_id, recovered):
    incident = current_row(db, Incident, proposal.incident_id)
    if not incident or incident.resource_id != proposal.resource_id or incident.project_id != proposal.project_id:
        raise HTTPException(409, "Incident binding changed.")
    previous = incident.status.value
    if incident.status != IncidentStatus.RESOLVED:
        if recovered and incident.status == IncidentStatus.OPEN:
            incident.status = IncidentStatus.ACKNOWLEDGED
            incident.acknowledged_by_id, incident.acknowledged_at = user.id, now()
        elif not recovered:
            incident.severity = IncidentSeverity.CRITICAL
    # Service health alone does not resolve the original incident.
    db.add(AuditLog(user_id=user.id, resource_type="incident", resource_id=str(incident.id),
        action="recovery_verified" if recovered else "recovery_escalated",
        details={"execution_id": str(execution_id), "previous_status": previous,
                 "new_status": incident.status.value, "review_required": True}))


def finish(db, user, proposal, execution_id, state, result, health, settings, *, commit=True):
    control = interlock(db, proposal.project_id, settings, allow_disabled=True)
    if control.disabled or settings.remediation_emergency_disabled:
        state, result = "CANCELLED", {"code": "emergency_disabled", "infrastructure_changed": False}
    record = db.get(RemediationExecution, execution_id, populate_existing=True)
    restart = record.mode == "restart"
    if restart:
        if state == "SUCCEEDED" and (not health.get("recovery_claimed") or now() >= utc(record.deadline_at)):
            state, result = "FAILED", {"code": "verification_expired"}
        if state != "SUCCEEDED":
            health = {**record.health, "status": "not_verified", "recovery_claimed": False}
            result = {**result, "infrastructure_changed": True if health.get("started_at") else None,
                      "review_required": True}
    changed = db.execute(update(RemediationExecution).where(RemediationExecution.id == execution_id,
        RemediationExecution.state == "RUNNING").values(state=state, finished_at=now(), result=result, health=health))
    if changed.rowcount:
        if restart:
            lifecycle(db, user, proposal, execution_id, state == "SUCCEEDED")
        db.execute(update(RemediationProposal).where(RemediationProposal.id == proposal.id,
            RemediationProposal.state == "RUNNING").values(state=state, version=RemediationProposal.version + 1))
        db.execute(update(RemediationResourceGuard).where(RemediationResourceGuard.resource_id == proposal.resource_id,
            RemediationResourceGuard.active_execution_id == execution_id).values(active_execution_id=None,
            cooldown_until=now() + timedelta(seconds=settings.remediation_cooldown_seconds)))
        audit(db, user, "remediation_finished", proposal.id, {"execution_id": str(execution_id), "state": state, **result})
    if commit:
        db.commit()
    return db.get(RemediationExecution, execution_id, populate_existing=True)


def reconcile(db, user, project_id, settings):
    """Explicit operator recovery of interrupted requests; never automatically retries I/O."""
    owned_project(db, user, project_id)
    overdue = list(db.execute(select(RemediationExecution, RemediationProposal).join(RemediationProposal).where(
        RemediationProposal.project_id == project_id, RemediationExecution.state == "RUNNING",
        RemediationExecution.deadline_at <= now())).all())
    for execution, proposal in overdue:
        finish(db, user, proposal, execution.id, "FAILED", {"code": "timeout", "infrastructure_changed": False},
               {"status": "not_verified"}, settings)
    return {"reconciled": len(overdue)}


async def execute(db, user, proposal_id, payload, settings, *, executor=None):
    proposal = owned_proposal(db, user, proposal_id)
    interlock(db, proposal.project_id, settings)
    prior = db.scalar(select(RemediationExecution).where(RemediationExecution.proposal_id == proposal_id))
    if prior:
        if prior.request_key == payload.request_key and (prior.mode == "dry_run") == payload.dry_run:
            return prior
        raise HTTPException(409, "Proposal already has an execution; retries cannot execute twice.")
    validate_current(db, proposal, settings)
    if not payload.dry_run and not settings.remediation_readonly_enabled:
        raise HTTPException(409, "Read-only executor is disabled; dry-run remains available.")
    changed = db.execute(update(RemediationProposal).where(RemediationProposal.id == proposal_id,
        RemediationProposal.state == "APPROVED", RemediationProposal.version == payload.expected_version)
        .values(state="RUNNING", version=RemediationProposal.version + 1))
    if changed.rowcount != 1:
        raise HTTPException(409, "Only a current approved proposal can execute.")
    start, execution_id = now(), uuid4()
    restart = proposal.action == "minishop_restart" and not payload.dry_run
    deadline = start + timedelta(seconds=settings.recovery_timeout_seconds if restart else settings.remediation_timeout_seconds)
    mode = "dry_run" if payload.dry_run else "preparation" if proposal.action == "minishop_restart_prepare" else "read_only"
    if restart:
        mode = "restart"
    execution = RemediationExecution(id=execution_id, proposal_id=proposal_id, requested_by_id=user.id,
        request_key=payload.request_key, state="RUNNING", mode=mode, started_at=start, deadline_at=deadline)
    db.add(execution)
    db.flush()
    claimed = db.execute(update(RemediationResourceGuard).where(RemediationResourceGuard.resource_id == proposal.resource_id,
        RemediationResourceGuard.active_execution_id.is_(None), RemediationResourceGuard.cooldown_until <= start)
        .values(active_execution_id=execution_id, cooldown_until=deadline + timedelta(seconds=settings.remediation_cooldown_seconds)))
    if claimed.rowcount != 1:
        raise HTTPException(409, "Resource is busy or cooling down.")
    audit(db, user, "remediation_started", proposal_id, {"execution_id": str(execution_id), "mode": mode})
    # Durable claim before external I/O; a process crash leaves an expiring RUNNING record.
    db.commit()
    health = {"status": "not_verified"}
    state, result = "SUCCEEDED", {"code": "dry_run_validated", "infrastructure_changed": False}
    try:
        if restart:
            def gate(evidence=None):
                interlock(db, proposal.project_id, settings)
                row = db.get(RemediationExecution, execution_id, populate_existing=True)
                active = owned_proposal(db, user, proposal_id)
                operator = db.get(User, user.id, populate_existing=True)
                if (row.state != "RUNNING" or active.state != "RUNNING" or not operator.is_active
                        or active.decided_by_id != user.id or operator.role not in (UserRole.ADMIN, UserRole.DEVOPS_ENGINEER)
                        or now() >= deadline):
                    raise ExecutorFailure("authorization_or_deadline_changed")
                validate_current(db, active, settings)
                if "autonomous" in active.policy and evidence is None and not row.health:
                    from app.services.autonomous_recovery import recheck
                    recheck(db, operator, active, settings)
                if evidence is not None:
                    if not row.health:
                        audit(db, user, "remediation_runtime_rebound", proposal_id,
                              {"execution_id": str(execution_id), "started_at": evidence["started_at"]})
                    row.health = {**evidence, "samples": list(evidence["samples"])}
                    row.result = {"code": "verifying_recovery", "infrastructure_changed": True}
                db.commit()

            async with asyncio.timeout(settings.recovery_timeout_seconds):
                gate()
                health = await recover(executor or BrokerExecutor(settings), proposal, execution_id,
                                       settings, gate, gate)
                result = {"code": "recovery_verified", "infrastructure_changed": True, "review_required": True}
        elif not payload.dry_run:
            async with asyncio.timeout(settings.remediation_timeout_seconds):
                adapter = executor or BrokerExecutor(settings)
                # Recheck the durable stop switch immediately before broker I/O.
                interlock(db, proposal.project_id, settings)
                if db.get(RemediationExecution, execution_id, populate_existing=True).state != "RUNNING":
                    raise HTTPException(409, "Execution cancelled.")
                db.commit()
                before = await adapter.inspect(proposal.resource_id, proposal.runtime_id,
                    diagnostics=proposal.action == "resource_diagnostics")
                interlock(db, proposal.project_id, settings)
                if db.get(RemediationExecution, execution_id, populate_existing=True).state != "RUNNING":
                    raise HTTPException(409, "Execution cancelled.")
                db.commit()
                after = await adapter.inspect(proposal.resource_id, proposal.runtime_id)
                observed = datetime.fromisoformat(after["observed_at"].replace("Z", "+00:00"))
                if observed.tzinfo is None or not start <= observed <= now():
                    raise ExecutorFailure("post_action_health_stale")
                healthy = after["healthy"] is True and after["running"] is True
                health = {"status": "healthy" if healthy else "unhealthy", "before": before, "after": after,
                          "recovery_claimed": False}
                state = "SUCCEEDED" if healthy else "FAILED"
                result = {"code": "restart_prepared_not_executed" if mode == "preparation" else "read_only_completed",
                          "infrastructure_changed": False}
                if not healthy:
                    result["code"] = "health_verification_failed"
                if mode == "preparation":
                    result["prepared_action"] = {"action": "minishop_restart", "resource_id": str(proposal.resource_id),
                        "runtime_id": proposal.runtime_id, "execution_enabled": False}
    except (TimeoutError, httpx.TimeoutException):
        state, result = "FAILED", {"code": "timeout", "infrastructure_changed": False}
    except ExecutorFailure as exc:
        state, result = "FAILED", {"code": exc.code, "infrastructure_changed": False}
    except HTTPException:
        db.rollback()
        state, result = "CANCELLED", {"code": "emergency_disabled", "infrastructure_changed": False}
    except asyncio.CancelledError:
        db.rollback()
        finish(db, user, proposal, execution_id, "CANCELLED", {"code": "request_cancelled", "infrastructure_changed": False}, health, settings)
        raise
    except Exception:
        db.rollback()
        state, result = "FAILED", {"code": "executor_unavailable", "infrastructure_changed": False}
    if restart:
        db.rollback()
    return finish(db, user, proposal, execution_id, state, result, health, settings)

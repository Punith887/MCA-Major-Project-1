"""Deterministic, owner-scoped evidence checks. Knowledge prose never selects actions."""
import re
from datetime import datetime, timezone, timedelta

from fastapi import HTTPException
from sqlalchemy import select

from app.models import Incident, InfrastructureResource, PredictiveAlert
from app.models.knowledge import KnowledgeArticle


def utc(stamp):
    return stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp.astimezone(timezone.utc)


def current_row(db, model, identity):
    # Lock evidence through the admission/approval commit on PostgreSQL. CAS and
    # the project write interlock provide admission safety on SQLite as well.
    return db.scalar(select(model).where(model.id == identity).with_for_update()
                     .execution_options(populate_existing=True))


def restart_enabled(settings):
    token = settings.remediation_restart_token.get_secret_value()
    return bool(settings.remediation_restart_enabled and settings.remediation_readonly_enabled
                and re.fullmatch(r"[A-Za-z0-9_-]{43,128}", token)
                and token != settings.remediation_broker_token.get_secret_value())


def evaluate(db, proposal, settings):
    if proposal.action == "minishop_restart" and (not restart_enabled(settings) or not proposal.incident_id):
        raise HTTPException(409, "Restart requires explicit enablement and current incident evidence.")
    if proposal.action not in {"health_check", "resource_diagnostics", "minishop_restart_prepare", "minishop_restart"}:
        raise HTTPException(422, "Action is not allowlisted.")
    resource = current_row(db, InfrastructureResource, proposal.resource_id)
    if resource is None or resource.project_id != proposal.project_id:
        raise HTTPException(422, "Resource must belong to this project.")
    runtime = resource.resource_name.removeprefix("minishop:")
    if (resource.resource_type != "docker_container" or resource.resource_name != f"minishop:{runtime}"
        or not re.fullmatch(r"[a-f0-9]{64}", runtime)
        or resource.id != settings.remediation_resource_id or runtime != settings.remediation_runtime_id):
        raise HTTPException(422, "Only the operator-pinned MiniShop resource and full runtime identity are allowed.")
    evidence = {}
    if proposal.incident_id:
        incident = current_row(db, Incident, proposal.incident_id)
        if not incident or incident.project_id != proposal.project_id or incident.resource_id != resource.id:
            raise HTTPException(422, "Incident must reference this project and resource.")
        if incident.status.value == "resolved":
            raise HTTPException(409, "Resolved incident evidence is no longer actionable.")
        evidence["incident"] = {"id": str(incident.id), "title": incident.title,
            "status": incident.status.value, "version": utc(incident.updated_at).isoformat()}
    if proposal.predictive_alert_id:
        alert = current_row(db, PredictiveAlert, proposal.predictive_alert_id)
        if not alert or alert.resource_id != resource.id:
            raise HTTPException(422, "Predictive alert must reference this resource.")
        now = datetime.now(timezone.utc)
        if not now - timedelta(minutes=30) <= utc(alert.detected_at) <= now + timedelta(seconds=5):
            raise HTTPException(409, "Predictive evidence is stale.")
        evidence["predictive_alert"] = {"id": str(alert.id), "metric": alert.metric,
            "current_value": alert.current_value, "predicted_value": alert.predicted_value,
            "detected_at": utc(alert.detected_at).isoformat(), "fingerprint": alert.fingerprint}
    if proposal.knowledge_article_id:
        article = current_row(db, KnowledgeArticle, proposal.knowledge_article_id)
        if not article or article.project_id != proposal.project_id or article.archived_at:
            raise HTTPException(422, "Knowledge article must be active and belong to this project.")
        evidence["knowledge"] = {"id": str(article.id), "title": article.title, "version": article.version,
                                  "untrusted": True}
    return runtime, evidence, {"allowed": True, "policy_version": "minishop-v1",
        "checks": ["owned_project", "pinned_minishop_identity", "current_resource_evidence", "allowlisted_action"],
        "actual_restart_enabled": restart_enabled(settings), "knowledge_is_executable": False,
        "cooldown_seconds": settings.remediation_cooldown_seconds}

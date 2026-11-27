"""Attach evidence only; never create, resolve, escalate or merge incidents."""
from datetime import datetime, timezone, timedelta
import hashlib
import json
import logging

from fastapi import HTTPException
from sqlalchemy import select

from app.models.audit_log import AuditLog
from app.models.incident import Incident
from app.models.infrastructure_resource import InfrastructureResource
from app.models.project import Project
from app.core.config import get_settings
from minishop.structured_logging import configure_logging, event as log_event

log = configure_logging("backend", get_settings().environment, get_settings().log_file)


def correlate_logs(db, user, resource, incident_id, events, findings):
    try:
        # Same lock ordering as anomaly persistence and lifecycle transitions.
        db.scalar(select(InfrastructureResource).where(InfrastructureResource.id == resource.id).with_for_update())
        incident = db.scalar(select(Incident).join(Project).where(
            Incident.id == incident_id, Incident.resource_id == resource.id,
            Incident.project_id == resource.project_id, Project.owner_id == user.id,
        ).with_for_update(of=Incident).execution_options(populate_existing=True))
        if incident is None:
            raise HTTPException(404, "Incident not found.")
        detected = incident.detected_at
        if detected.tzinfo is None:
            detected = detected.replace(tzinfo=timezone.utc)
        relevant = [r for r in events if abs(datetime.fromisoformat(r["timestamp"]) - detected) <= timedelta(minutes=15)]
        if not relevant:
            raise HTTPException(422, "No log evidence within 15 minutes of incident detection.")
        # Stable event identity makes retries independent of query order and page size.
        ids = sorted({r["event_id"] for r in relevant})
        digest = hashlib.sha256(json.dumps(ids).encode()).hexdigest()
        action = "incident_log_evidence"
        existing = db.scalar(select(AuditLog).where(
            AuditLog.resource_id == str(incident.id), AuditLog.action == action,
            AuditLog.details["fingerprint"].as_string() == digest,
        ).limit(1))
        if existing:
            db.rollback()
            return {"audit_id": existing.id, "created": False}
        row = AuditLog(user_id=user.id, action=action, resource_type="incident", resource_id=str(incident.id),
                       details={"fingerprint": digest, "resource_id": str(resource.id),
                                "event_ids": ids, "event_count": len(ids),
                                "request_ids": sorted({r["request_id"] for r in relevant if r.get("request_id")})[:20],
                                "findings": findings, "association": "resource_and_time_not_root_cause"})
        db.add(row)
        db.commit()
        log_event(log, logging.INFO, "Incident log evidence attached", action="incident_log_evidence",
                  category="incident_management", incident_id=str(incident.id))
        return {"audit_id": row.id, "created": True}
    except Exception:
        db.rollback()
        raise

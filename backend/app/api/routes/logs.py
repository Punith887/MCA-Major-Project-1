"""Project-owned, bounded log search and explicit incident evidence attachment."""
from datetime import datetime, timezone, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.permissions import require_roles
from app.database.connection import get_db
from app.models.audit_log import AuditLog
from app.models.incident import Incident
from app.models.project import Project
from app.models.user import User, UserRole
from app.services.log_service import authorize_source, validate_window, get_log_reader, LogBackendUnavailable
from app.services.log_analysis import analyze_logs
from app.services.log_correlation import correlate_logs

router = APIRouter(tags=["logs"])


class LogQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: UUID
    source: Literal["backend", "minishop"]
    start: datetime
    end: datetime
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL", "UNKNOWN"] | None = None
    request_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    search: str | None = Field(default=None, min_length=1, max_length=100)
    incident_id: UUID | None = None
    page: int = Field(default=1, ge=1, le=10)
    page_size: int = Field(default=100, ge=1, le=100)


def normalize_event(event: dict) -> dict:
    path = event.get("path", "") or ""
    action = event.get("action", "") or ""
    source = event.get("service", "")
    category = event.get("category")
    if category is None:
        if source == "minishop":
            category = "minishop"
        elif path.startswith("/auth") or event.get("error_category") == "authentication_failure":
            category = "authentication"
        elif path.startswith("/incidents") or action.startswith("incident_"):
            category = "incident_management"
        elif action.startswith("anomaly_") or "detection" in action or path.startswith("/anomalies"):
            category = "ml_engine"
        else:
            category = "backend"
    level = event.get("level") if event.get("level") in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"} else "UNKNOWN"
    status = event.get("status_code")
    message = event.get("message") or "Recorded application event."
    if message == "HTTP request completed" and status is not None:
        message = f"API request {'completed successfully' if 200 <= status < 400 else 'failed'} with HTTP status {status}."
    elif action == "anomaly_detection_completed":
        sample_count = event.get("sample_count")
        anomaly_count = event.get("anomalies_created")
        message = (f"Detection completed. {sample_count} samples analyzed and "
                   f"{anomaly_count} new anomalies persisted.") if sample_count is not None and anomaly_count is not None else "ML detection completed."
    elif action == "incident_log_evidence":
        message = "Supporting log evidence attached to an incident; this does not establish causation."
    elif action == "login_success":
        message = "Login succeeded."
    elif action == "login_failed":
        message = "Login attempt failed."
    return {**event, "category": category, "severity": level, "message": message,
            "incident_id": event.get("incident_id")}


def owned_incident(db, user, incident_id, resource=None):
    row = db.scalar(select(Incident).join(Project).where(Incident.id == incident_id, Project.owner_id == user.id))
    if row is None or (resource is not None and row.resource_id != resource.id):
        raise HTTPException(404, "Incident not found.")
    return row


def fetch(query, db, user, *, analysis=False):
    validate_window(query.start, query.end)
    resource = authorize_source(db, user, query.project_id, query.source)
    start, end = query.start, query.end
    if query.incident_id:
        incident = owned_incident(db, user, query.incident_id, resource)
        detected = incident.detected_at
        if detected.tzinfo is None:
            detected = detected.replace(tzinfo=timezone.utc)
        start, end = max(start, detected - timedelta(minutes=15)), min(end, detected + timedelta(minutes=15))
        if start >= end:
            return resource, {"events": [], "truncated": False, "invalid_entries": 0}
    reader = get_log_reader()
    try:
        result = reader.search(query.source, start, end,
                               None if analysis else query.level,
                               None if analysis else query.request_id,
                               None if analysis else query.search)
    except LogBackendUnavailable:
        raise HTTPException(503, "Log storage is unavailable or returned invalid data.") from None
    return resource, result


@router.get("/logs")
def search_logs(query: LogQuery = Query(), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _, result = fetch(query, db, user)
    result["events"] = [normalize_event(event) for event in result["events"]]
    offset = (query.page - 1) * query.page_size
    return {**result, "events": result["events"][offset:offset + query.page_size],
            "page": query.page, "page_size": query.page_size, "matched_within_cap": len(result["events"]),
            "has_more": offset + query.page_size < min(len(result["events"]), query.page_size * 10),
            "incident_match": "resource_and_time" if query.incident_id else None}


@router.get("/logs/anomalies")
def log_anomalies(query: LogQuery = Query(), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if query.level or query.request_id or query.search or query.incident_id:
        raise HTTPException(422, "Analysis requires unfiltered source logs.")
    _, result = fetch(query, db, user, analysis=True)
    return analyze_logs(**result, start=query.start, end=query.end)


@router.post("/incidents/{incident_id}/log-evidence")
def attach_evidence(incident_id: UUID, query: LogQuery,
                    user: User = Depends(require_roles(UserRole.ADMIN)),
                    db: Session = Depends(get_db)):
    # Check incident ownership before querying storage. Never accept evidence from callers.
    owned_incident(db, user, incident_id)
    query = query.model_copy(update={"incident_id": incident_id})
    resource, result = fetch(query, db, user)
    if result["truncated"] or result["invalid_entries"]:
        raise HTTPException(422, "Incomplete evidence; narrow the time window.")
    try:
        if db.get_bind().dialect.name == "postgresql":
            db.execute(text("SET LOCAL lock_timeout = '5s'"))
        # No findings computed on filtered data; evidence association is not detection.
        return correlate_logs(db, user, resource, incident_id, result["events"], [])
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Incident evidence could not be saved.") from None


@router.get("/incidents/{incident_id}/log-evidence")
def read_evidence(incident_id: UUID, user: User = Depends(require_roles(UserRole.ADMIN)), db: Session = Depends(get_db)):
    owned_incident(db, user, incident_id)
    rows = db.scalars(select(AuditLog).where(AuditLog.action == "incident_log_evidence",
                      AuditLog.resource_id == str(incident_id)).order_by(AuditLog.id.desc()).limit(20)).all()
    return [{"audit_id": row.id, **row.details} for row in rows]

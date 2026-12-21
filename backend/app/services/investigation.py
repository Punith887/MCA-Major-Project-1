"""Single-flight automatic incident investigations. Never dispatch a recovery action."""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from threading import BoundedSemaphore, Thread
from uuid import UUID

from sqlalchemy import select

from app.models import Anomaly, Incident, Project, User, AuditLog
from app.models.user import UserRole
from app.services.explanation_service import generate_insights
from app.services.knowledge_service import retrieve
from app.services.log_service import authorize_source, get_log_reader, LogBackendUnavailable
from app.services.project_preferences import preferences
from fastapi import HTTPException

slot = BoundedSemaphore(1)
log = logging.getLogger(__name__)


def submit(sessions, owner, incident, settings):
    if not slot.acquire(blocking=False):
        log.warning("Automatic investigation busy")
        return

    def process():
        try:
            with sessions() as db:
                investigate(db, owner, UUID(str(incident)), settings)
        except Exception:
            log.warning("Automatic investigation failed")
        finally:
            slot.release()
    try:
        Thread(target=process, daemon=True, name="incident-investigation").start()
    except RuntimeError:
        slot.release()
        log.warning("Automatic investigation unavailable")


def investigate(db, owner, key, settings):
    incident = db.scalar(select(Incident).join(Project).where(
        Incident.id == key, Project.owner_id == owner).with_for_update(of=Incident))
    user = db.get(User, owner)
    if not incident or not user or not user.is_active or user.role not in (UserRole.ADMIN, UserRole.DEVOPS_ENGINEER):
        return
    since = datetime.now(timezone.utc) - timedelta(minutes=5)
    # Serialize per owner across application processes without holding locks during provider I/O.
    db.scalar(select(User.id).where(User.id == owner).with_for_update())
    if db.scalar(select(AuditLog.id).where(AuditLog.action == "investigation_started",
            AuditLog.user_id == owner, AuditLog.created_at >= since).limit(1)):
        return
    db.add(AuditLog(action="investigation_started", user_id=owner, resource_type="incident",
                    resource_id=str(key), details={"actor_name":"Automatic investigation","outcome":"started"}))
    db.commit()
    knowledge = retrieve(db, user, key)
    counts = None
    try:
        resource = authorize_source(db, user, incident.project_id, "minishop")
        if resource.id == incident.resource_id:
            end = datetime.now(timezone.utc)
            result = get_log_reader().search("minishop", end-timedelta(minutes=5), end)
            rows = result["events"]
            counts = {"total":len(rows),"errors":sum((e.get("status_code") or 0) >= 500 for e in rows),
                      "truncated":result["truncated"]}
    except (HTTPException, LogBackendUnavailable):
        pass
    if preferences(db, incident.project_id)[1].local_only:
        settings = settings.model_copy(update={"insight_provider":"deterministic"})
    anomalies = db.scalars(select(Anomaly).where(Anomaly.incident_id == key)
                           .order_by(Anomaly.detected_at.desc()).limit(5)).all()
    insight = asyncio.run(generate_insights(incident, anomalies, settings, knowledge=knowledge, log_counts=counts))
    db.add(AuditLog(action="investigation_completed", user_id=owner, resource_type="incident",
        resource_id=str(key), details={"actor_name":"Automatic investigation", "outcome":insight.provider,
            "reason":insight.fallback_reason, "summary":insight.summary, "logs":counts,
            "articles":[a["article_id"] for a in knowledge.get("articles", [])[:5]],
            "evidence":insight.model_dump(mode="json")["evidence"]}))
    db.commit()

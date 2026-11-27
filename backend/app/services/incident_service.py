from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.incident import Incident, IncidentStatus
from app.models.infrastructure_resource import InfrastructureResource
from app.models.project import Project
from app.models.user import User, UserRole
import logging
from app.core.config import get_settings
from minishop.structured_logging import configure_logging, event as log_event

log = configure_logging("backend", get_settings().environment, get_settings().log_file)


class IncidentNotFoundError(ValueError):
    """The incident is missing or outside the authenticated owner's scope."""


class IncidentPermissionError(ValueError):
    """The authenticated actor cannot mutate incidents."""


class InvalidIncidentTransitionError(ValueError):
    """Raised when an incident status transition is not allowed."""


_ALLOWED_TRANSITIONS = {
    (IncidentStatus.OPEN, IncidentStatus.ACKNOWLEDGED),
    (IncidentStatus.OPEN, IncidentStatus.RESOLVED),
    (IncidentStatus.ACKNOWLEDGED, IncidentStatus.RESOLVED),
}


def validate_incident_transition(
    current_status: IncidentStatus,
    requested_status: IncidentStatus,
) -> None:
    """Validate an incident status change without modifying application state."""
    if (current_status, requested_status) not in _ALLOWED_TRANSITIONS:
        raise InvalidIncidentTransitionError(
            f"Cannot transition incident from {current_status.value} "
            f"to {requested_status.value}."
        )


def acknowledge_incident(db: Session, incident_id: UUID, actor: User) -> Incident:
    return _transition_incident(db, incident_id, actor, IncidentStatus.ACKNOWLEDGED)


def resolve_incident(db: Session, incident_id: UUID, actor: User) -> Incident:
    return _transition_incident(db, incident_id, actor, IncidentStatus.RESOLVED)


def _transition_incident(
    db: Session, incident_id: UUID, actor: User, requested_status: IncidentStatus
) -> Incident:
    """Own the request session's commit/rollback, including the audit event.

    Pass the authenticated actor and a session without unrelated pending writes.
    PostgreSQL READ COMMITTED locks resource before incident, matching detection.
    SQLite ignores row locks and cannot provide the same concurrency guarantee.
    """
    try:
        if not actor.is_active or actor.role not in (
            UserRole.ADMIN, UserRole.DEVOPS_ENGINEER
        ):
            raise IncidentPermissionError("Incident mutation is not permitted.")

        owned = (
            select(Incident)
            .join(Project, Project.id == Incident.project_id)
            .where(Incident.id == incident_id, Project.owner_id == actor.id)
        )
        # Read only the identifier here: never validate a cached status before locking.
        reference = db.execute(owned.with_only_columns(Incident.resource_id)).first()
        if reference is None:
            raise IncidentNotFoundError("Incident not found.")
        if reference.resource_id is not None:
            db.scalar(
                select(InfrastructureResource)
                .where(InfrastructureResource.id == reference.resource_id)
                .with_for_update()
            )
        incident = db.scalar(
            owned.with_for_update(of=Incident)
            .execution_options(populate_existing=True)
        )
        if incident is None:
            raise IncidentNotFoundError("Incident not found.")
        previous_status = incident.status
        validate_incident_transition(previous_status, requested_status)
        now = datetime.now(timezone.utc)
        if requested_status == IncidentStatus.ACKNOWLEDGED:
            incident.acknowledged_at = now
            incident.acknowledged_by_id = actor.id
            action = "incident_acknowledged"
        else:
            incident.resolved_at = now
            incident.resolved_by_id = actor.id
            action = "incident_resolved"
        incident.status = requested_status
        incident.updated_at = now
        db.add(AuditLog(
            user_id=actor.id,
            action=action,
            resource_type="incident",
            resource_id=str(incident.id),
            created_at=now,
            details={
                "incident_id": str(incident.id),
                "resource_id": str(incident.resource_id) if incident.resource_id else None,
                "previous_status": previous_status.value,
                "new_status": requested_status.value,
            },
        ))
        db.commit()
        log_event(log, logging.INFO, "Incident updated", action=action,
                  category="incident_management", incident_id=str(incident.id))
        return incident
    except Exception:
        db.rollback()
        raise

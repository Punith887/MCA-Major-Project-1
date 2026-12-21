from collections.abc import Callable
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.permissions import require_roles
from app.database.connection import get_db
from app.models.incident import Incident
from app.models.project import Project
from app.models.anomaly import Anomaly
from app.core.config import get_settings
from app.services.explanation_service import explain_incident, generate_insights
from app.schemas.insight import InsightRead
from app.services.knowledge_service import retrieve
from app.models.user import User, UserRole
from app.schemas.incident import IncidentRead
from app.services.incident_service import (
    acknowledge_incident, resolve_incident, IncidentNotFoundError,
    IncidentPermissionError, InvalidIncidentTransitionError,
)

router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.post("/{incident_id}/insights", response_model=InsightRead)
async def insights(
    incident_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Same read authorization as explanations, including viewers of owned projects.
    incident = db.scalar(select(Incident).join(Project).where(
        Incident.id == incident_id, Project.owner_id == user.id,
    ))
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    anomalies = list(db.scalars(select(Anomaly).where(Anomaly.incident_id == incident_id)
                               .order_by(Anomaly.detected_at.desc(), Anomaly.id).limit(5)).all())
    from app.services.project_preferences import preferences
    settings = get_settings()
    if preferences(db, incident.project_id)[1].local_only:
        settings = settings.model_copy(update={"insight_provider": "deterministic"})
    return await generate_insights(incident, anomalies, settings, knowledge=retrieve(db, user, incident_id))


@router.get("/{incident_id}/explanation")
def explanation(incident_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    incident = db.scalar(select(Incident).join(Project).where(
        Incident.id == incident_id, Project.owner_id == user.id,
    ))
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    anomalies = list(db.scalars(select(Anomaly).where(Anomaly.incident_id == incident_id)
                               .order_by(Anomaly.detected_at.desc()).limit(5)).all())
    return explain_incident(incident, anomalies, model=get_settings().local_explanation_model)


@router.get("", response_model=list[IncidentRead])
def list_incidents(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Incident]:
    return list(    db.scalars(
        select(Incident)
        .join(Project, Project.id == Incident.project_id)
        .where(Project.owner_id == user.id)
        .order_by(Incident.detected_at.desc())
    ).all())


def _run_lifecycle_operation(
    operation: Callable[[Session, UUID, User], Incident],
    db: Session,
    incident_id: UUID,
    user: User,
) -> Incident:
    try:
        if db.get_bind().dialect.name == "postgresql":
            # Transaction-local: cannot leak into a pooled connection after commit.
            db.execute(text("SET LOCAL lock_timeout = '5s'"))
        return operation(db, incident_id, user)
    except IncidentNotFoundError:
        raise HTTPException(status_code=404, detail="Incident not found.") from None
    except IncidentPermissionError:
        raise HTTPException(status_code=403, detail="You do not have permission to perform this action.") from None
    except InvalidIncidentTransitionError:
        raise HTTPException(status_code=409, detail="Incident transition is not allowed.") from None
    except SQLAlchemyError as exc:
        db.rollback()
        if isinstance(exc, DBAPIError) and getattr(exc.orig, "sqlstate", None) == "55P03":
            raise HTTPException(
                status_code=503,
                detail="Incident is temporarily unavailable. Please try again.",
            ) from None
        raise HTTPException(status_code=500, detail="Incident update could not be completed.") from None


@router.post("/{incident_id}/acknowledge", response_model=IncidentRead)
def acknowledge(
    incident_id: UUID,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.DEVOPS_ENGINEER)),
    db: Session = Depends(get_db),
) -> Incident:
    return _run_lifecycle_operation(acknowledge_incident, db, incident_id, user)


@router.post("/{incident_id}/resolve", response_model=IncidentRead)
def resolve(
    incident_id: UUID,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.DEVOPS_ENGINEER)),
    db: Session = Depends(get_db),
) -> Incident:
    return _run_lifecycle_operation(resolve_incident, db, incident_id, user)

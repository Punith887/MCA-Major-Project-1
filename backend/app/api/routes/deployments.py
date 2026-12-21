from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.database.connection import get_db
from app.models import AuditLog
from app.models.deployment import Deployment
from app.models.project import Project
from app.models.user import User
from app.schemas.deployment import DeploymentRead

router = APIRouter(prefix="/deployments", tags=["deployments"])


@router.get("", response_model=list[DeploymentRead])
def list_deployments(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DeploymentRead]:
    releases = list(db.scalars(select(Deployment).join(Project).where(
        Project.owner_id == user.id
    ).order_by(Deployment.created_at.desc(), Deployment.id.desc())))

    failures = [str(r.id) for r in releases if r.status in ("failed", "unverified")]
    diagnostics = {}
    if failures:
        events = select(AuditLog.resource_id, AuditLog.details).where(
            AuditLog.resource_type == "deployment", AuditLog.resource_id.in_(failures),
            AuditLog.action.in_(("ci_report", "release_health"))
        ).order_by(AuditLog.id.desc())
        for key, details in db.execute(events):
            diagnostics.setdefault(key, (details or {}).get("diagnostic"))
    return [DeploymentRead.model_validate(r).model_copy(update={"diagnostic": diagnostics.get(str(r.id))})
            for r in releases]

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_prometheus_client
from app.core.config import get_settings
from app.core.permissions import require_roles
from app.database.connection import get_db
from app.models.audit_log import AuditLog
from app.models.user import User, UserRole
from app.services.automatic_detection import CONFIG, owned_resource, preferences, monitor_status

from app.services.monitoring_lifecycle import validate_enable

router = APIRouter(prefix="/monitoring/resources", tags=["automatic detection"])


class MonitorSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = Field(strict=True)
    interval_seconds: int = Field(default=15, ge=15, le=300, strict=True)


@router.get("/{resource_id}/automatic-detection")
def read_status(resource_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    resource = owned_resource(db, user, resource_id)
    if resource is None:
        raise HTTPException(404, "MiniShop resource not found.")
    return monitor_status(db, resource, get_settings().auto_detector_enabled)


@router.post("/{resource_id}/automatic-detection")
def configure(resource_id: UUID, payload: MonitorSettings,
              user: User = Depends(require_roles(UserRole.ADMIN, UserRole.DEVOPS_ENGINEER)),
              db: Session = Depends(get_db), source=Depends(get_prometheus_client)):
    resource = owned_resource(db, user, resource_id, lock=True)
    if resource is None:
        raise HTTPException(404, "MiniShop resource not found.")
    if payload.enabled:
        validate_enable(resource, get_settings().auto_detector_enabled, source)
    values = payload.model_dump()
    if preferences(db, resource_id) != values:
        db.add(AuditLog(user_id=user.id, action=CONFIG, resource_type="infrastructure_resource",
                        resource_id=str(resource_id), details=values))
        db.commit()
    return monitor_status(db, resource, get_settings().auto_detector_enabled)

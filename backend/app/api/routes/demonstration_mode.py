from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.config import get_settings
from app.core.permissions import require_roles
from app.database.connection import get_db
from app.models.user import User, UserRole
from app.services.automatic_detection import owned_resource
from app.services.demonstration_mode import change_mode, mode_status

router = APIRouter(prefix="/monitoring/resources", tags=["demonstration mode"])
operator = require_roles(UserRole.ADMIN, UserRole.DEVOPS_ENGINEER)


class ModeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["manual", "aiops", "restore"]
    expected_revision: int = Field(ge=0, strict=True)


@router.get("/{resource_id}/demonstration-mode")
def read_mode(resource_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        if db.get_bind().dialect.name == "postgresql":
            db.execute(text("SET LOCAL lock_timeout = '2s'"))
        # Serialize the config and mode reads with either configuration writer.
        resource = owned_resource(db, user, resource_id, lock=True)
        if resource is None:
            raise HTTPException(404, "MiniShop resource not found.")
        return mode_status(db, resource, get_settings().auto_detector_enabled)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Mode status unavailable.") from None


@router.post("/{resource_id}/demonstration-mode")
def write_mode(resource_id: UUID, payload: ModeRequest, user: User = Depends(operator),
               db: Session = Depends(get_db)):
    try:
        if db.get_bind().dialect.name == "postgresql":
            db.execute(text("SET LOCAL lock_timeout = '2s'"))
        resource = owned_resource(db, user, resource_id, lock=True)
        if resource is None:
            raise HTTPException(404, "MiniShop resource not found.")
        change_mode(db, resource, user, payload.mode, payload.expected_revision)
        # change_mode may have committed: reacquire for a coherent status read.
        if db.get_bind().dialect.name == "postgresql":
            db.execute(text("SET LOCAL lock_timeout = '2s'"))
        resource = owned_resource(db, user, resource_id, lock=True)
        if resource is None:
            raise HTTPException(404, "MiniShop resource not found.")
        return mode_status(db, resource, get_settings().auto_detector_enabled)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Mode update or confirmation unavailable. Refresh status before retrying.") from None

"""Versioned project preferences. Operator configuration remains authoritative."""
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from app.models import AuditLog


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    interval_seconds: int = Field(60, ge=15, le=900)
    prediction_seconds: int = Field(300, ge=300, le=3600)
    latency_ms: int = Field(1500, ge=50, le=3000)
    local_only: bool = False
    lock_stop: bool = False


def preferences(db, pid):
    row = db.scalar(select(AuditLog).where(
        AuditLog.resource_type == "project", AuditLog.resource_id == str(pid),
        AuditLog.action == "project_preferences_saved").order_by(AuditLog.id.desc()).limit(1))
    return (row.id, Preferences.model_validate(row.details["preferences"])) if row else (0, Preferences())

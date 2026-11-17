from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.incident import IncidentSeverity, IncidentStatus


class IncidentRead(BaseModel):
    id: UUID
    project_id: UUID
    resource_id: UUID | None
    title: str
    description: str | None
    severity: IncidentSeverity
    status: IncidentStatus
    detected_at: datetime
    resolved_at: datetime | None
    acknowledged_at: datetime | None
    acknowledged_by_id: UUID | None
    resolved_by_id: UUID | None
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Action = Literal["health_check", "resource_diagnostics", "minishop_restart_prepare", "minishop_restart"]
State = Literal["PENDING", "APPROVED", "REJECTED", "RUNNING", "SUCCEEDED", "FAILED", "CANCELLED"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)


class ProposalCreate(Strict):
    project_id: UUID
    resource_id: UUID
    incident_id: UUID | None = None
    predictive_alert_id: UUID | None = None
    knowledge_article_id: UUID | None = None
    action: Action
    request_key: str = Field(min_length=8, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")

    @model_validator(mode="after")
    def evidence_required(self):
        if not (self.incident_id or self.predictive_alert_id):
            raise ValueError("Incident or predictive alert evidence is required.")
        return self


class Decision(Strict):
    expected_version: int = Field(ge=1, strict=True)
    decision: Literal["approve", "reject", "cancel"]
    reason: str = Field(min_length=1, max_length=500, pattern=r"\S")


class Execute(Strict):
    expected_version: int = Field(ge=1, strict=True)
    request_key: str = Field(min_length=8, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    dry_run: bool = Field(default=True, strict=True)


class ControlWrite(Strict):
    disabled: bool = Field(strict=True)
    expected_version: int = Field(ge=0, strict=True)


class ProposalRead(Strict):
    id: UUID
    project_id: UUID
    resource_id: UUID
    incident_id: UUID | None
    predictive_alert_id: UUID | None
    knowledge_article_id: UUID | None
    action: Action
    state: State
    version: int
    runtime_id: str
    evidence: dict
    policy: dict
    decision_reason: str | None
    created_at: datetime
    expires_at: datetime


class ExecutionRead(Strict):
    id: UUID
    proposal_id: UUID
    state: State
    mode: Literal["dry_run", "read_only", "preparation", "restart"]
    started_at: datetime
    deadline_at: datetime
    finished_at: datetime | None
    result: dict
    health: dict

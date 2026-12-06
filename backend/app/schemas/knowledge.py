from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
OptionalBody = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]


class RunbookWrite(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    prerequisites: Body
    steps: list[Body] = Field(min_length=1, max_length=20)
    validation: Body
    rollback: Body


class ArticleFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: ShortText
    symptoms: Body
    causes: Body
    recommended_actions: Body
    incident_ids: list[UUID] = Field(default_factory=list, max_length=20)
    verified_outcome: OptionalBody = ""
    outcome_evidence: OptionalBody = ""
    outcome_incident_id: UUID | None = None
    runbook: RunbookWrite | None = None


class ArticleWrite(ArticleFields):
    @model_validator(mode="after")
    def validate_outcome(self):
        if len(set(self.incident_ids)) != len(self.incident_ids):
            raise ValueError("Incident references must be unique.")
        if self.verified_outcome:
            if not self.outcome_evidence or self.outcome_incident_id not in self.incident_ids:
                raise ValueError("An outcome requires evidence and a linked resolved incident.")
        elif self.outcome_evidence or self.outcome_incident_id is not None:
            raise ValueError("Outcome evidence requires an outcome statement.")
        return self


class ArticleCreate(ArticleWrite):
    project_id: UUID


class ArticleEdit(ArticleWrite):
    # Full editable document replacement; omitted outcome/runbook clears it.
    expected_version: int = Field(ge=1, strict=True)


class ArchiveWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1, strict=True)


class ArticleRead(ArticleFields):
    id: UUID
    project_id: UUID
    version: int
    created_by_id: UUID | None
    updated_by_id: UUID | None
    verified_by_id: UUID | None
    verified_at: datetime | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime

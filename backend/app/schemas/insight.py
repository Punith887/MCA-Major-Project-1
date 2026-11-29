"""Separate untrusted model content from backend-owned response metadata."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Reference = Annotated[str, StringConstraints(pattern=r"^E[1-5]$")]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Observation(StrictModel):
    text: Text
    evidence_refs: list[Reference] = Field(min_length=1, max_length=5)


class InsightContent(StrictModel):
    summary: Text
    evidence_refs: list[Reference] = Field(max_length=5)
    observations: list[Observation] = Field(max_length=5)
    uncertainties: list[Text] = Field(min_length=1, max_length=5)
    suggested_checks: list[Text] = Field(max_length=5)


class InsightEvidence(StrictModel):
    reference: Reference
    observed_at: str
    metrics: dict[str, float]


class InsightRead(InsightContent):
    provider: Literal["deterministic", "local", "gemini"]
    requested_provider: Literal["deterministic", "local", "gemini"]
    model: str | None
    advisory_only: Literal[True] = True
    fallback_reason: Literal[
        "not_configured", "no_evidence", "busy", "throttled", "rate_limited",
        "timeout", "invalid_response", "provider_unavailable",
    ] | None
    retry_after_seconds: int | None = None
    evidence: list[InsightEvidence] = Field(max_length=5)

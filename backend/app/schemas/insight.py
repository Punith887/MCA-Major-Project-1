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


class KnowledgeMatch(StrictModel):
    article_id: str
    version: int | None = None
    match: Literal["linked", "terms", "concept"] | None = None
    title: str
    score: float
    symptoms: str
    causes: str
    recommended_actions: str
    verified_outcome: str
    outcome_incident_id: str | None
    verification: Literal["operator_attested", "not_recorded"]


class HistoricalMatch(StrictModel):
    same_http_signal: bool = False
    incident_id: str
    title: str
    status: str
    detected_at: str
    resolved_at: str | None
    score: float


class RelatedKnowledge(StrictModel):
    articles: list[KnowledgeMatch] = Field(max_length=5)
    similar_incidents: list[HistoricalMatch] = Field(max_length=5)
    method: Literal["concept_lexical_recent_200", "bm25_concept_linked_200"]
    untrusted: Literal[True]
    notice: str


class InsightRead(InsightContent):
    knowledge: RelatedKnowledge | None = None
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

"""Durable controlled operations; independent of legacy audit-backed simulations."""
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.database.base import Base

STATES = "'PENDING','APPROVED','REJECTED','RUNNING','SUCCEEDED','FAILED','CANCELLED'"
ACTIONS = "'health_check','resource_diagnostics','minishop_restart_prepare','minishop_restart'"


class RemediationProposal(Base):
    __tablename__ = "remediation_proposals"
    __table_args__ = (
        CheckConstraint(f"state IN ({STATES})", name="ck_remediation_state"),
        CheckConstraint(f"action IN ({ACTIONS})", name="ck_remediation_action"),
        CheckConstraint("version > 0", name="ck_remediation_version"),
        CheckConstraint("incident_id IS NOT NULL OR predictive_alert_id IS NOT NULL", name="ck_remediation_evidence"),
        UniqueConstraint("project_id", "request_key", name="uq_remediation_request"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"), index=True)
    resource_id: Mapped[UUID] = mapped_column(ForeignKey("infrastructure_resources.id", ondelete="RESTRICT"), index=True)
    incident_id: Mapped[UUID | None] = mapped_column(ForeignKey("incidents.id", ondelete="RESTRICT"))
    predictive_alert_id: Mapped[UUID | None] = mapped_column(ForeignKey("predictive_alerts.id", ondelete="RESTRICT"))
    knowledge_article_id: Mapped[UUID | None] = mapped_column(ForeignKey("knowledge_articles.id", ondelete="RESTRICT"))
    created_by_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    decided_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    request_key: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(40))
    state: Mapped[str] = mapped_column(String(16), default="PENDING")
    version: Mapped[int] = mapped_column(Integer, default=1)
    runtime_id: Mapped[str] = mapped_column(String(64))
    evidence: Mapped[dict] = mapped_column(JSON)
    policy: Mapped[dict] = mapped_column(JSON)
    decision_reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RemediationExecution(Base):
    __tablename__ = "remediation_executions"
    __table_args__ = (
        UniqueConstraint("proposal_id", name="uq_remediation_execution_proposal"),
        CheckConstraint("state IN ('RUNNING','SUCCEEDED','FAILED','CANCELLED')", name="ck_execution_state"),
        CheckConstraint("mode IN ('dry_run','read_only','preparation','restart')", name="ck_execution_mode"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    proposal_id: Mapped[UUID] = mapped_column(ForeignKey("remediation_proposals.id", ondelete="RESTRICT"))
    requested_by_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    request_key: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(16))
    mode: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    health: Mapped[dict] = mapped_column(JSON, default=dict)


class RemediationControl(Base):
    __tablename__ = "remediation_controls"
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"), primary_key=True)
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)


class RemediationResourceGuard(Base):
    __tablename__ = "remediation_resource_guards"
    resource_id: Mapped[UUID] = mapped_column(ForeignKey("infrastructure_resources.id", ondelete="RESTRICT"), primary_key=True)
    active_execution_id: Mapped[UUID | None] = mapped_column(ForeignKey("remediation_executions.id", ondelete="RESTRICT"))
    cooldown_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))

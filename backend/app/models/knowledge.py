"""Operator-authored knowledge; never evidence of an automated recovery."""
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON, Uuid

from app.database.base import Base


class KnowledgeArticle(Base):
    __tablename__ = "knowledge_articles"
    __table_args__ = (
        Index("ix_knowledge_project_archived", "project_id", "archived_at"),
        CheckConstraint("version > 0", name="ck_knowledge_version"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    symptoms: Mapped[str] = mapped_column(Text)
    causes: Mapped[str] = mapped_column(Text)
    recommended_actions: Mapped[str] = mapped_column(Text)
    verified_outcome: Mapped[str] = mapped_column(Text, default="")
    outcome_evidence: Mapped[str] = mapped_column(Text, default="")
    outcome_incident_id: Mapped[UUID | None] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"))
    verified_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    incident_links: Mapped[list["KnowledgeIncident"]] = relationship(cascade="all, delete-orphan", lazy="selectin")
    runbook: Mapped["TroubleshootingRunbook | None"] = relationship(cascade="all, delete-orphan", uselist=False, lazy="selectin")


class KnowledgeIncident(Base):
    __tablename__ = "knowledge_incidents"
    article_id: Mapped[UUID] = mapped_column(ForeignKey("knowledge_articles.id", ondelete="CASCADE"), primary_key=True)
    incident_id: Mapped[UUID] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), primary_key=True)


class TroubleshootingRunbook(Base):
    __tablename__ = "troubleshooting_runbooks"
    article_id: Mapped[UUID] = mapped_column(ForeignKey("knowledge_articles.id", ondelete="CASCADE"), primary_key=True)
    prerequisites: Mapped[str] = mapped_column(Text)
    steps: Mapped[list[str]] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    validation: Mapped[str] = mapped_column(Text)
    rollback: Mapped[str] = mapped_column(Text)

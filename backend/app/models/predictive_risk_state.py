from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.database.base import Base


class PredictiveRiskState(Base):
    __tablename__ = "predictive_risk_states"

    __table_args__ = (
        CheckConstraint(
            "metric IN ('cpu', 'memory')",
            name="ck_predictive_risk_metric",
        ),
        CheckConstraint(
            "active_risk IN ('normal', 'high', 'critical')",
            name="ck_predictive_risk_level",
        ),
        CheckConstraint(
            "(active_risk = 'normal' AND episode_id IS NULL) OR "
            "(active_risk IN ('high', 'critical') AND episode_id IS NOT NULL)",
            name="ck_predictive_risk_episode",
        ),
    )

    resource_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "infrastructure_resources.id",
            ondelete="CASCADE",
        ),
        primary_key=True,
    )

    metric: Mapped[str] = mapped_column(
        String(20),
        primary_key=True,
    )

    active_risk: Mapped[str] = mapped_column(
        String(20),
        default="normal",
        nullable=False,
    )

    episode_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )

    last_evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    last_observation_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


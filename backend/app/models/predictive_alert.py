from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.database.base import Base


class PredictiveAlert(Base):
    __tablename__ = "predictive_alerts"

    __table_args__ = (
        UniqueConstraint(
            "resource_id",
            "fingerprint",
            name="uq_predictive_alert_resource_fingerprint",
        ),
        Index(
            "ix_predictive_alerts_resource_detected_at",
            "resource_id",
            "detected_at",
        ),
        CheckConstraint(
            "metric IN ('cpu', 'memory')",
            name="ck_predictive_alert_metric",
        ),
        CheckConstraint(
            "severity IN ('high', 'critical')",
            name="ck_predictive_alert_severity",
        ),
        CheckConstraint(
            "threshold IN (80, 90)",
            name="ck_predictive_alert_threshold",
        ),
        CheckConstraint(
            "horizon_minutes IN (5, 15, 30)",
            name="ck_predictive_alert_horizon",
        ),
        CheckConstraint(
            "current_value >= 0 AND current_value <= 100",
            name="ck_predictive_alert_current_value",
        ),
        CheckConstraint(
            "predicted_value >= threshold AND predicted_value <= 100",
            name="ck_predictive_alert_predicted_value",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    resource_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "infrastructure_resources.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    metric: Mapped[str] = mapped_column(
        String(20), nullable=False
    )

    severity: Mapped[str] = mapped_column(
        String(20), nullable=False
    )

    current_value: Mapped[float] = mapped_column(
        Float, nullable=False
    )

    predicted_value: Mapped[float] = mapped_column(
        Float, nullable=False
    )

    threshold: Mapped[int] = mapped_column(
        Integer, nullable=False
    )

    horizon_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False
    )

    predicted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    fingerprint: Mapped[str] = mapped_column(
        String(64), nullable=False
    )

    details: Mapped[dict] = mapped_column(
        JSON, nullable=False, default=dict
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

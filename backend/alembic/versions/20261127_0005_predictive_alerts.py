"""Add persistent predictive alerts.

Revision ID: 20261127_0005
Revises: 20261115_0004
"""

from alembic import op
import sqlalchemy as sa


revision = "20261127_0005"
down_revision = "20261115_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "predictive_alerts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("metric", sa.String(20), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("current_value", sa.Float(), nullable=False),
        sa.Column("predicted_value", sa.Float(), nullable=False),
        sa.Column("threshold", sa.Integer(), nullable=False),
        sa.Column("horizon_minutes", sa.Integer(), nullable=False),
        sa.Column(
            "predicted_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["resource_id"],
            ["infrastructure_resources.id"],
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "resource_id",
            "fingerprint",
            name="uq_predictive_alert_resource_fingerprint",
        ),
        sa.CheckConstraint(
            "metric IN ('cpu', 'memory')",
            name="ck_predictive_alert_metric",
        ),
        sa.CheckConstraint(
            "severity IN ('high', 'critical')",
            name="ck_predictive_alert_severity",
        ),
        sa.CheckConstraint(
            "threshold IN (80, 90)",
            name="ck_predictive_alert_threshold",
        ),
        sa.CheckConstraint(
            "horizon_minutes IN (5, 15, 30)",
            name="ck_predictive_alert_horizon",
        ),
        sa.CheckConstraint(
            "current_value >= 0 AND current_value <= 100",
            name="ck_predictive_alert_current_value",
        ),
        sa.CheckConstraint(
            "predicted_value >= threshold AND predicted_value <= 100",
            name="ck_predictive_alert_predicted_value",
        ),
    )

    op.create_index(
        "ix_predictive_alerts_resource_detected_at",
        "predictive_alerts",
        ["resource_id", "detected_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_predictive_alerts_resource_detected_at",
        table_name="predictive_alerts",
    )
    op.drop_table("predictive_alerts")

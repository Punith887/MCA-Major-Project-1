"""Add persistent predictive risk states.

Revision ID: 20261127_0006
Revises: 20261127_0005
"""

from alembic import op
import sqlalchemy as sa


revision = "20261127_0006"
down_revision = "20261127_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "predictive_risk_states",
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("metric", sa.String(20), nullable=False),
        sa.Column("active_risk", sa.String(20), nullable=False),
        sa.Column("episode_id", sa.Uuid(), nullable=True),
        sa.Column(
            "last_evaluated_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "last_observation_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("resource_id", "metric"),
        sa.ForeignKeyConstraint(
            ["resource_id"],
            ["infrastructure_resources.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "metric IN ('cpu', 'memory')",
            name="ck_predictive_risk_metric",
        ),
        sa.CheckConstraint(
            "active_risk IN ('normal', 'high', 'critical')",
            name="ck_predictive_risk_level",
        ),
        sa.CheckConstraint(
            "(active_risk = 'normal' AND episode_id IS NULL) OR "
            "(active_risk IN ('high', 'critical') AND episode_id IS NOT NULL)",
            name="ck_predictive_risk_episode",
        ),
    )


def downgrade() -> None:
    op.drop_table("predictive_risk_states")


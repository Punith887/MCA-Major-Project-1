"""Add incident lifecycle timestamps and actor references.

Revision ID: 20261115_0004
Revises: 20261102_0003
"""

from alembic import op
import sqlalchemy as sa


revision = "20261115_0004"
down_revision = "20261102_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("incidents") as batch_op:
        batch_op.add_column(
            sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column("acknowledged_by_id", sa.Uuid(), nullable=True)
        )
        batch_op.add_column(sa.Column("resolved_by_id", sa.Uuid(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            )
        )
        batch_op.create_foreign_key(
            "fk_incidents_acknowledged_by_id_users",
            "users",
            ["acknowledged_by_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_incidents_resolved_by_id_users",
            "users",
            ["resolved_by_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("incidents") as batch_op:
        batch_op.drop_constraint(
            "fk_incidents_resolved_by_id_users",
            type_="foreignkey",
        )
        batch_op.drop_constraint(
            "fk_incidents_acknowledged_by_id_users",
            type_="foreignkey",
        )
        batch_op.drop_column("updated_at")
        batch_op.drop_column("resolved_by_id")
        batch_op.drop_column("acknowledged_by_id")
        batch_op.drop_column("acknowledged_at")

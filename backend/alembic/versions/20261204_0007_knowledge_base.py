"""Project knowledge articles, incident references and manual runbooks.

Revision ID: 20261204_0007
Revises: 20261127_0006
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261204_0007"
down_revision = "20261127_0006"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("knowledge_articles",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("symptoms", sa.Text(), nullable=False),
        sa.Column("causes", sa.Text(), nullable=False),
        sa.Column("recommended_actions", sa.Text(), nullable=False),
        sa.Column("verified_outcome", sa.Text(), nullable=False),
        sa.Column("outcome_evidence", sa.Text(), nullable=False),
        sa.Column("outcome_incident_id", sa.Uuid(), sa.ForeignKey("incidents.id", ondelete="SET NULL")),
        sa.Column("verified_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("version > 0", name="ck_knowledge_version"),
    )
    op.create_index("ix_knowledge_project_archived", "knowledge_articles", ["project_id", "archived_at"])
    op.create_table("knowledge_incidents",
        sa.Column("article_id", sa.Uuid(), sa.ForeignKey("knowledge_articles.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("incident_id", sa.Uuid(), sa.ForeignKey("incidents.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_table("troubleshooting_runbooks",
        sa.Column("article_id", sa.Uuid(), sa.ForeignKey("knowledge_articles.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("prerequisites", sa.Text(), nullable=False),
        sa.Column("steps", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("validation", sa.Text(), nullable=False),
        sa.Column("rollback", sa.Text(), nullable=False),
    )


def downgrade():
    op.drop_table("troubleshooting_runbooks")
    op.drop_table("knowledge_incidents")
    op.drop_index("ix_knowledge_project_archived", table_name="knowledge_articles")
    op.drop_table("knowledge_articles")

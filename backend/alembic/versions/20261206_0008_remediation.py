"""Durable approval-gated remediation, execution history and atomic admission guards.

Revision ID: 20261206_0008
Revises: 20261204_0007
"""
from alembic import op
import sqlalchemy as sa

revision = "20261206_0008"
down_revision = "20261204_0007"
branch_labels = None
depends_on = None


def ref(name, target, nullable=False, primary_key=False):
    return sa.Column(name, sa.Uuid(), sa.ForeignKey(target, ondelete="RESTRICT"), nullable=nullable, primary_key=primary_key)


def upgrade():
    op.create_table("remediation_proposals",
        sa.Column("id", sa.Uuid(), primary_key=True),
        ref("project_id", "projects.id"), ref("resource_id", "infrastructure_resources.id"),
        ref("incident_id", "incidents.id", True), ref("predictive_alert_id", "predictive_alerts.id", True),
        ref("knowledge_article_id", "knowledge_articles.id", True),
        ref("created_by_id", "users.id"), ref("decided_by_id", "users.id", True),
        sa.Column("request_key", sa.String(64), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("runtime_id", sa.String(64), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False), sa.Column("policy", sa.JSON(), nullable=False),
        sa.Column("decision_reason", sa.String(500)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("state IN ('PENDING','APPROVED','REJECTED','RUNNING','SUCCEEDED','FAILED','CANCELLED')", name="ck_remediation_state"),
        sa.CheckConstraint("action IN ('health_check','resource_diagnostics','minishop_restart_prepare')", name="ck_remediation_action"),
        sa.CheckConstraint("version > 0", name="ck_remediation_version"),
        sa.CheckConstraint("incident_id IS NOT NULL OR predictive_alert_id IS NOT NULL", name="ck_remediation_evidence"),
        sa.UniqueConstraint("project_id", "request_key", name="uq_remediation_request"))
    for field in ("project_id", "resource_id"):
        op.create_index(f"ix_remediation_proposals_{field}", "remediation_proposals", [field])
    op.create_table("remediation_executions",
        sa.Column("id", sa.Uuid(), primary_key=True), ref("proposal_id", "remediation_proposals.id"),
        ref("requested_by_id", "users.id"), sa.Column("request_key", sa.String(64), nullable=False),
        sa.Column("state", sa.String(16), nullable=False), sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("result", sa.JSON(), nullable=False), sa.Column("health", sa.JSON(), nullable=False),
        sa.UniqueConstraint("proposal_id", name="uq_remediation_execution_proposal"),
        sa.CheckConstraint("state IN ('RUNNING','SUCCEEDED','FAILED','CANCELLED')", name="ck_execution_state"),
        sa.CheckConstraint("mode IN ('dry_run','read_only','preparation')", name="ck_execution_mode"))
    op.create_table("remediation_controls", ref("project_id", "projects.id", primary_key=True),
        sa.Column("disabled", sa.Boolean(), nullable=False), sa.Column("version", sa.Integer(), nullable=False))
    op.create_table("remediation_resource_guards", ref("resource_id", "infrastructure_resources.id", primary_key=True),
        ref("active_execution_id", "remediation_executions.id", True),
        sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=False))


def downgrade():
    op.drop_table("remediation_resource_guards")
    op.drop_table("remediation_controls")
    op.drop_table("remediation_executions")
    op.drop_index("ix_remediation_proposals_resource_id", table_name="remediation_proposals")
    op.drop_index("ix_remediation_proposals_project_id", table_name="remediation_proposals")
    op.drop_table("remediation_proposals")

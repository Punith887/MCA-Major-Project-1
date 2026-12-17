"""Allow separately approved restart proposals and executions."""
from alembic import op

revision = "20261217_0009"
down_revision = "20261206_0008"
branch_labels = depends_on = None


def constraints(enabled):
    for table, name, field, old, extra in (
        ("remediation_proposals", "ck_remediation_action", "action",
         "'health_check','resource_diagnostics','minishop_restart_prepare'", "minishop_restart"),
        ("remediation_executions", "ck_execution_mode", "mode",
         "'dry_run','read_only','preparation'", "restart"),
    ):
        choices = old + (f",'{extra}'" if enabled else "")
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(name, type_="check")
            batch.create_check_constraint(name, f"{field} IN ({choices})")


def upgrade():
    constraints(True)


def downgrade():
    # Refuse incompatible retained history instead of deleting it.
    constraints(False)

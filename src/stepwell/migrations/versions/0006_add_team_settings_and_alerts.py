"""Add team settings and alerts"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "alerts",
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_try_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["step_id"], ["steps.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("step_id", "status"),
    )
    op.create_index(op.f("ix_alerts_next_try_at"), "alerts", ["next_try_at"], unique=False)
    op.add_column("teams", sa.Column("retention_days", sa.Integer(), nullable=True))
    op.add_column("teams", sa.Column("slack_webhook", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("teams", "slack_webhook")
    op.drop_column("teams", "retention_days")
    op.drop_index(op.f("ix_alerts_next_try_at"), table_name="alerts")
    op.drop_table("alerts")

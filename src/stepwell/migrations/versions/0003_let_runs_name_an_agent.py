"""Let runs name an agent"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agents",
        sa.Column(
            "registered_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.execute("UPDATE agents SET registered_at = created_at")
    op.add_column("runs", sa.Column("agent_name", sa.String(), nullable=True))
    op.execute(
        "UPDATE runs SET agent_name = agents.name FROM agents WHERE agents.id = runs.agent_id"
    )
    op.alter_column("runs", "agent_name", nullable=False)


def downgrade() -> None:
    op.drop_column("runs", "agent_name")
    op.drop_column("agents", "registered_at")

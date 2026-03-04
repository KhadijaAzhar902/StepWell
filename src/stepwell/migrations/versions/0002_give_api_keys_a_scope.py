"""Give API keys a scope"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing keys get the scope that cannot approve anything.
    op.add_column(
        "api_keys", sa.Column("scope", sa.String(), nullable=False, server_default="worker")
    )
    op.alter_column("api_keys", "scope", server_default=None)
    op.create_check_constraint("scope_valid", "api_keys", "scope IN ('worker', 'manage')")


def downgrade() -> None:
    op.drop_column("api_keys", "scope")

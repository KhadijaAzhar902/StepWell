"""Spread usage over several rows"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("usage", sa.Column("part", sa.Integer(), nullable=False, server_default="0"))
    op.alter_column("usage", "part", server_default=None)
    op.drop_constraint("usage_pkey", "usage")
    op.create_primary_key("usage_pkey", "usage", ["team_id", "day", "agent_name", "part"])


def downgrade() -> None:
    op.execute(
        "CREATE TEMP TABLE total ON COMMIT DROP AS SELECT team_id, day, agent_name, sum(runs) AS runs,"
        " sum(model_calls) AS model_calls, sum(tool_calls) AS tool_calls,"
        " sum(input_tokens) AS input_tokens, sum(output_tokens) AS output_tokens"
        " FROM usage GROUP BY team_id, day, agent_name"
    )
    op.execute("DELETE FROM usage")
    op.drop_constraint("usage_pkey", "usage")
    op.drop_column("usage", "part")
    op.create_primary_key("usage_pkey", "usage", ["team_id", "day", "agent_name"])
    op.execute(
        "INSERT INTO usage (team_id, day, agent_name, runs, model_calls, tool_calls, input_tokens, output_tokens)"
        " SELECT * FROM total"
    )

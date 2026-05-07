"""Alembic entry point. The caller supplies an open connection."""

from alembic import context

import stepwell.accounts.models
import stepwell.audit  # noqa: F401 - registers its table
from stepwell.engine.models import Base

context.configure(connection=context.config.attributes["connection"], target_metadata=Base.metadata)
with context.begin_transaction():
    context.run_migrations()

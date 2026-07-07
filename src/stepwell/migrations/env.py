"""Alembic entry point. The caller supplies an open connection."""

from alembic import context

import stepwell.accounts.models
import stepwell.alerts
import stepwell.audit
import stepwell.usage  # noqa: F401 - these imports register the tables
from stepwell.engine.models import Base

context.configure(connection=context.config.attributes["connection"], target_metadata=Base.metadata)
with context.begin_transaction():
    context.run_migrations()

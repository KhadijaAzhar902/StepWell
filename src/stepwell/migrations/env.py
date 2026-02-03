"""Alembic entry point. The caller supplies an open connection."""

from alembic import context

from stepwell.engine.models import Base

context.configure(connection=context.config.attributes["connection"], target_metadata=Base.metadata)
with context.begin_transaction():
    context.run_migrations()

from typing import cast

from alembic import context
from sqlalchemy.engine import Connection

from shuttle_scholar.persistence.models import Base

connection = cast(Connection, context.config.attributes["connection"])
context.configure(connection=connection, target_metadata=Base.metadata)
with context.begin_transaction():
    context.run_migrations()

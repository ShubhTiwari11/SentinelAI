from alembic import context

from sentinel.store import metadata, store

with store.db.connect() as conn:
    context.configure(connection=conn, target_metadata=metadata)
    with context.begin_transaction():
        context.run_migrations()

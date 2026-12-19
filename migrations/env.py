from alembic import context
from sqlalchemy import create_engine

from config import DATABASE_URL
from db_base import Base
import models

target_metadata = Base.metadata

def include_object(obj, name, type_, reflected, compare_to):
    if type_ == 'index' and name in {'ix_documents_search_text', 'ix_chunks_embedding'}:
        return context.get_context().dialect.name == 'postgresql'
    return True

if context.is_offline_mode():
    context.configure(url=DATABASE_URL, target_metadata=target_metadata,
                      literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, include_object=include_object)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()

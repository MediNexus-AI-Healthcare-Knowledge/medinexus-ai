"""Alembic environment shared by every service that owns a PostgreSQL schema."""

from alembic import context
from sqlalchemy import MetaData, create_engine, pool, text

from .database import UtcDateTime


def _render_item(type_, item, _):
    """Keeps application classes out of migrations, so that old migrations never break."""
    return "sa.DateTime(timezone=True)" if type_ == "type" and isinstance(item, UtcDateTime) else False


def run(metadata: MetaData, schema: str, url: str) -> None:
    options = {
        "target_metadata": metadata,
        "version_table_schema": schema,
        "include_schemas": True,
        "render_item": _render_item,
        "include_name": lambda name, type_, _: name == schema if type_ == "schema" else True,
    }
    if context.is_offline_mode():
        context.configure(url=url, literal_binds=True, **options)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, **options)
        with context.begin_transaction():
            # In Kubernetes several copies of a service start together. The others wait here, and then find nothing to do.
            connection.execute(text("select pg_advisory_xact_lock(hashtext(:schema))"), {"schema": schema})
            context.run_migrations()

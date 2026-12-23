from collections.abc import Iterator
from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy import JSON, DateTime, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.types import TypeDecorator

# JSONB in PostgreSQL, plain JSON in the SQLite database that unit tests use.
JsonType = JSON().with_variant(JSONB(), "postgresql")


class UtcDateTime(TypeDecorator):
    """Always returns timezone-aware UTC values, which SQLite does not do by itself."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


def utcnow() -> datetime:
    return datetime.now(UTC)


def create_session_factory(url: str) -> sessionmaker[Session]:
    # Without this, a database error would put what the user typed into the log.
    options = {"hide_parameters": True}
    if url.startswith("sqlite"):
        # For unit tests (in memory) and scripts/run_local.py (a file). SQLite has no schemas, so the prefix is dropped.
        options = {"poolclass": StaticPool} if url == "sqlite://" else {}
        engine = create_engine(
            url, connect_args={"check_same_thread": False, "timeout": 15}, **options, hide_parameters=True
        )
        schemas = {name: None for name in ("identity", "documents", "chat", "workflow", "audit")}
        engine = engine.execution_options(schema_translate_map=schemas)
    else:
        engine = create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=10, **options)
    return sessionmaker(engine, expire_on_commit=False)


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session

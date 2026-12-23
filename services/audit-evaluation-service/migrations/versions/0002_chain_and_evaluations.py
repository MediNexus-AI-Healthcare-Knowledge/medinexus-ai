"""audit chain and evaluations

Revision ID: 0002
Revises: 0001
"""

from types import SimpleNamespace

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.chain import START, content_hash

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.add_column("audit_events", sa.Column("position", sa.BigInteger()), schema="audit")
    op.add_column("audit_events", sa.Column("previous_hash", sa.String(length=64)), schema="audit")
    op.add_column("audit_events", sa.Column("hash", sa.String(length=64)), schema="audit")
    _seal_existing_events()
    for column in ("position", "previous_hash", "hash"):
        op.alter_column("audit_events", column, nullable=False, schema="audit")
    op.create_unique_constraint("audit_events_position_key", "audit_events", ["position"], schema="audit")
    op.execute(
        """
        create function audit.refuse_change() returns trigger language plpgsql as $$
        begin raise exception 'audit events can not be changed or deleted'; end $$
        """
    )
    op.execute(
        """
        create trigger audit_events_are_final before update or delete or truncate on audit.audit_events
        for each statement execute function audit.refuse_change()
        """
    )

    op.create_table(
        "evaluation_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dataset", sa.String(length=100), nullable=False),
        sa.Column("answered_by", sa.String(length=200), nullable=False),
        sa.Column("judge", sa.String(length=200), nullable=True),
        sa.Column("started_by", sa.String(length=200), nullable=False),
        sa.Column("sample_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column("averages", JSON, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        schema="audit",
    )
    op.create_index("ix_audit_evaluation_runs_created_at", "evaluation_runs", ["created_at"], schema="audit")
    op.create_table(
        "evaluation_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("outcome", sa.String(length=40), nullable=False),
        sa.Column("expected_outcome", sa.String(length=40), nullable=False),
        sa.Column("scores", JSON, nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["audit.evaluation_runs.id"]),
        sa.PrimaryKeyConstraint("id"),
        schema="audit",
    )
    op.create_index("ix_audit_evaluation_results_run_id", "evaluation_results", ["run_id"], schema="audit")


def _seal_existing_events() -> None:
    """Protects events recorded before this version from now on. It can't show that they were unchanged until now."""
    connection = op.get_bind()
    names = ("event_id", "event_type", "producer", "actor_id", "correlation_id", "occurred_at", "recorded_at")
    links = ("position", "previous_hash", "hash")
    events = sa.table("audit_events", *map(sa.column, (*names, *links)), sa.column("payload", JSON), schema="audit")
    rows = connection.execute(sa.select(events).order_by(events.c.recorded_at, events.c.event_id)).all()
    previous = START
    for position, row in enumerate(rows, 1):
        event = SimpleNamespace(**{**row._mapping, "position": position, "previous_hash": previous})
        event.hash = content_hash(event)
        connection.execute(
            events.update()
            .where(events.c.event_id == event.event_id)
            .values(position=position, previous_hash=previous, hash=event.hash)
        )
        previous = event.hash


def downgrade() -> None:
    op.drop_table("evaluation_results", schema="audit")
    op.drop_table("evaluation_runs", schema="audit")
    op.execute("drop trigger audit_events_are_final on audit.audit_events")
    op.execute("drop function audit.refuse_change()")
    for column in ("hash", "previous_hash", "position"):
        op.drop_column("audit_events", column, schema="audit")

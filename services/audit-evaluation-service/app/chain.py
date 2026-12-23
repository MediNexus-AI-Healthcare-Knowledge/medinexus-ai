"""Makes changes to the audit trail detectable.

Every row holds a hash of its own content and of the row before it. Changing, removing or inserting a row breaks the
chain from that point. Someone who can rewrite the whole table could also rebuild the chain, so each new hash is
written to the log as well, which is kept in another system.
"""

import hashlib
import json
from datetime import UTC

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .models import AuditEvent
from .schemas import ChainCheck

START = "0" * 64
LOCK = 7_301_944  # Any fixed number. Only one writer at a time may add to the chain.


def seal(session: Session, event: AuditEvent) -> None:
    """Links a new row to the last one. Call it in the transaction that adds the row."""
    if session.get_bind().dialect.name == "postgresql":
        session.execute(text("select pg_advisory_xact_lock(:key)"), {"key": LOCK})
    last = session.execute(
        select(AuditEvent.position, AuditEvent.hash).order_by(AuditEvent.position.desc()).limit(1)
    ).first()
    event.position, event.previous_hash = (last.position + 1, last.hash) if last else (1, START)
    event.hash = content_hash(event)


def content_hash(event: AuditEvent) -> str:
    content = {
        "position": event.position,
        "event_id": str(event.event_id),
        "event_type": str(event.event_type),
        "producer": event.producer,
        "actor_id": event.actor_id,
        "correlation_id": event.correlation_id,
        "occurred_at": event.occurred_at.astimezone(UTC).isoformat(),
        "payload": event.payload,
        "previous_hash": event.previous_hash,
    }
    return hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def check(session: Session) -> ChainCheck:
    previous, expected = START, 1
    rows = session.scalars(select(AuditEvent).order_by(AuditEvent.position).execution_options(yield_per=500))
    for event in rows:
        if (event.position, event.previous_hash, event.hash) != (expected, previous, content_hash(event)):
            return ChainCheck(intact=False, checked=expected - 1, broken_at=expected, last_hash=previous)
        previous, expected = event.hash, expected + 1
    return ChainCheck(intact=True, checked=expected - 1, broken_at=None, last_hash=previous)

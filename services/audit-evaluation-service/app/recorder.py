import logging
import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from medinexus_shared.messaging import EventBus
from medinexus_shared.schemas import Event, EventType

from .chain import seal
from .models import AuditEvent, KnowledgeGap

logger = logging.getLogger(__name__)


class AuditRecorder:
    """Stores every event, and opens a knowledge gap when an answer could not be supported."""

    def __init__(self, sessions: sessionmaker[Session]):
        self._sessions = sessions

    def subscribe(self, events: EventBus) -> None:
        for event_type in EventType:
            events.subscribe(event_type, self.record)

    def record(self, event: Event) -> None:
        event_id = uuid.UUID(event.event_id)
        with self._sessions() as session:
            if session.get(AuditEvent, event_id):
                return  # A repeated event.
            row = AuditEvent(
                event_id=event_id,
                event_type=event.event_type,
                producer=event.producer,
                actor_id=event.actor_id,
                correlation_id=event.correlation_id,
                occurred_at=event.occurred_at,
                payload=event.payload,
            )
            seal(session, row)
            session.add(row)
            if event.event_type == EventType.KNOWLEDGE_GAP:
                session.add(
                    KnowledgeGap(
                        id=event_id,
                        question=event.payload["question"],
                        reason=event.payload["reason"],
                        message_id=event.payload.get("message_id"),
                    )
                )
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                if session.get(AuditEvent, event_id) is None:
                    raise  # Not a repeated event, so let the bus retry it.
                return
        logger.info("audit event recorded", extra={"audit_position": row.position, "audit_hash": row.hash})

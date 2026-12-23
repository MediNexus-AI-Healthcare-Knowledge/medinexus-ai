import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from medinexus_shared.messaging import EventBus
from medinexus_shared.schemas import Event, EventType

from .models import AuditEvent, KnowledgeGap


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
            session.add(
                AuditEvent(
                    event_id=event_id,
                    event_type=event.event_type,
                    producer=event.producer,
                    actor_id=event.actor_id,
                    correlation_id=event.correlation_id,
                    occurred_at=event.occurred_at,
                    payload=event.payload,
                )
            )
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

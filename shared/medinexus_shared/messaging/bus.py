"""The event bus interface. Handlers must be idempotent, because delivery is at least once."""

import logging
from collections import defaultdict
from collections.abc import Callable
from typing import Protocol

from ..logging import correlation_id_var, get_correlation_id
from ..schemas.events import Event, EventType

logger = logging.getLogger(__name__)
Handler = Callable[[Event], None]
MAX_DELIVERIES = 5


class EventBus(Protocol):
    def publish(self, event: Event) -> None: ...

    def subscribe(self, event_type: EventType, handler: Handler) -> None: ...

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def ping(self) -> None: ...


def with_correlation_id(event: Event) -> Event:
    return event if event.correlation_id else event.model_copy(update={"correlation_id": get_correlation_id()})


def handle(handler: Handler, event: Event) -> None:
    """Run a handler under the correlation ID of the request that caused the event."""
    reset = correlation_id_var.set(event.correlation_id)
    try:
        handler(event)
        logger.info("event handled", extra={"event_type": event.event_type, "event_id": event.event_id})
    finally:
        correlation_id_var.reset(reset)


class InMemoryEventBus:
    """For unit tests. Calls handlers immediately, inside publish()."""

    def __init__(self):
        self.published: list[Event] = []
        self._handlers: dict[EventType, list[Handler]] = defaultdict(list)

    def publish(self, event: Event) -> None:
        event = with_correlation_id(event)
        self.published.append(event)
        for handler in self._handlers[event.event_type]:
            handle(handler, event)

    def subscribe(self, event_type: EventType, handler: Handler) -> None:
        self._handlers[event_type].append(handler)

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def ping(self) -> None: ...

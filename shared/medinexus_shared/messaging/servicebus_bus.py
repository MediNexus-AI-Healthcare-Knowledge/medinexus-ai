"""Azure Service Bus adapter: one topic per event type, one subscription per consuming service.

The topics and subscriptions are infrastructure and must exist already. infrastructure/azure creates them when the
application is deployed, and scripts/check_azure.py for development.
"""

import contextlib
import logging
import threading

from azure.identity import DefaultAzureCredential
from azure.servicebus import AutoLockRenewer, ServiceBusClient, ServiceBusMessage
from azure.servicebus.exceptions import ServiceBusError

from ..schemas.events import Event, EventType
from .bus import Handler, handle, with_context

logger = logging.getLogger(__name__)

# Who receives which event. infrastructure/azure/modules/data.bicep holds the same list.
AUDIT = "audit-evaluation-service"
SUBSCRIPTIONS = {
    EventType.DOCUMENT_UPLOADED: ("document-service", AUDIT),
    EventType.DOCUMENT_PROCESSED: ("knowledge-service", AUDIT),
    EventType.APPROVAL_REQUESTED: ("document-service", AUDIT),
    EventType.APPROVAL_DECIDED: ("document-service", "agent-orchestration-service", AUDIT),
    EventType.CHAT_COMPLETED: (AUDIT,),
    EventType.KNOWLEDGE_GAP: (AUDIT,),
}


def create_missing_topics(connection_string: str) -> None:
    from azure.core.exceptions import ResourceExistsError
    from azure.servicebus.management import ServiceBusAdministrationClient

    with ServiceBusAdministrationClient.from_connection_string(connection_string) as client:
        for event_type, subscriptions in SUBSCRIPTIONS.items():
            with contextlib.suppress(ResourceExistsError):
                client.create_topic(event_type.value)
            for name in subscriptions:
                with contextlib.suppress(ResourceExistsError):
                    # Five attempts, as with the local bus.
                    client.create_subscription(event_type.value, name, max_delivery_count=5)


class ServiceBusEventBus:
    def __init__(self, namespace: str | None, subscription: str, connection_string: str | None = None):
        if connection_string:
            self._client = ServiceBusClient.from_connection_string(connection_string)
        else:
            self._client = ServiceBusClient(namespace, DefaultAzureCredential())
        self._subscription = subscription
        self._handlers: dict[EventType, Handler] = {}
        self._threads: list[threading.Thread] = []
        self._stopping = threading.Event()

    def publish(self, event: Event) -> None:
        event = with_context(event)
        message = ServiceBusMessage(
            event.model_dump_json(),
            message_id=event.event_id,
            correlation_id=event.correlation_id,
            subject=event.event_type.value,
            content_type="application/json",
        )
        with self._client.get_topic_sender(event.event_type.value) as sender:
            sender.send_messages(message)
        logger.info("event published", extra={"event_type": event.event_type, "event_id": event.event_id})

    def subscribe(self, event_type: EventType, handler: Handler) -> None:
        self._handlers[event_type] = handler

    def start(self) -> None:
        for event_type, handler in self._handlers.items():
            thread = threading.Thread(target=self._run, args=(event_type, handler), daemon=True)
            thread.start()
            self._threads.append(thread)

    def stop(self) -> None:
        self._stopping.set()
        for thread in self._threads:
            thread.join(timeout=10)
        self._client.close()

    def ping(self) -> None:
        if not all(thread.is_alive() for thread in self._threads):
            raise RuntimeError("an event consumer has stopped")

    def _run(self, event_type: EventType, handler: Handler) -> None:
        while not self._stopping.is_set():
            try:
                self._receive(event_type, handler)
            except ServiceBusError as exc:
                logger.warning("event bus unavailable, retrying", extra={"reason": str(exc)})
                self._stopping.wait(5)

    def _receive(self, event_type: EventType, handler: Handler) -> None:
        # Extraction can outlast the default message lock, so keep renewing it.
        with (
            AutoLockRenewer(max_lock_renewal_duration=600) as renewer,
            self._client.get_subscription_receiver(event_type.value, self._subscription) as receiver,
        ):
            while not self._stopping.is_set():
                for message in receiver.receive_messages(max_message_count=1, max_wait_time=5):
                    renewer.register(receiver, message)
                    try:
                        event = Event.model_validate_json(str(message))
                    except ValueError:
                        receiver.dead_letter_message(message, reason="unreadable event")
                        continue
                    try:
                        handle(handler, event)
                    except Exception:
                        logger.exception("event handler failed", extra={"event_id": event.event_id})
                        receiver.abandon_message(message)
                    else:
                        receiver.complete_message(message)

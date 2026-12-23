"""Azure Service Bus adapter: one topic per event type, one subscription per consuming service.

The topics and subscriptions are infrastructure and must exist already. Set the maximum delivery
count of each subscription to 5 to match the local adapter.
"""

import logging
import threading

from azure.identity import DefaultAzureCredential
from azure.servicebus import AutoLockRenewer, ServiceBusClient, ServiceBusMessage
from azure.servicebus.exceptions import ServiceBusError

from ..schemas.events import Event, EventType
from .bus import Handler, handle, with_correlation_id

logger = logging.getLogger(__name__)


class ServiceBusEventBus:
    def __init__(self, namespace: str, subscription: str):
        self._client = ServiceBusClient(namespace, DefaultAzureCredential())
        self._subscription = subscription
        self._handlers: dict[EventType, Handler] = {}
        self._threads: list[threading.Thread] = []
        self._stopping = threading.Event()

    def publish(self, event: Event) -> None:
        event = with_correlation_id(event)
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

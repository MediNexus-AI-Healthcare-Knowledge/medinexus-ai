"""Local stand-in for Azure Service Bus, built on Redis Streams.

A stream plays the part of a topic, and a consumer group the part of a subscription.
"""

import logging
import socket
import threading
import uuid

import redis

from ..schemas.events import Event, EventType
from .bus import MAX_DELIVERIES, Handler, handle, with_correlation_id

logger = logging.getLogger(__name__)
PREFIX = "mnx:events:"
DEAD_LETTER = PREFIX + "dead-letter"
STREAM_LENGTH = 10_000


class RedisStreamsEventBus:
    def __init__(self, client: redis.Redis, subscription: str, retry_after_ms: int = 10_000):
        self._redis = client
        self._group = subscription
        self._consumer = f"{socket.gethostname()}-{uuid.uuid4().hex[:8]}"
        self._retry_after_ms = retry_after_ms
        self._handlers: dict[str, Handler] = {}
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    def publish(self, event: Event) -> None:
        event = with_correlation_id(event)
        stream = PREFIX + event.event_type
        self._redis.xadd(stream, {"event": event.model_dump_json()}, maxlen=STREAM_LENGTH, approximate=True)
        logger.info("event published", extra={"event_type": event.event_type, "event_id": event.event_id})

    def subscribe(self, event_type: EventType, handler: Handler) -> None:
        self._handlers[PREFIX + event_type] = handler

    def start(self) -> None:
        if self._handlers and self._thread is None:
            self._thread = threading.Thread(target=self._run, name="event-consumer", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        if self._thread:
            self._thread.join(timeout=10)

    def ping(self) -> None:
        self._redis.ping()
        if self._thread and not self._thread.is_alive():
            raise RuntimeError("the event consumer has stopped")

    def _run(self) -> None:
        groups_ready = False
        while not self._stopping.is_set():
            try:
                if not groups_ready:
                    self._create_groups()
                    groups_ready = True
                self.poll(block_ms=1000)
            except redis.RedisError as exc:
                # Also covers a Redis restart that lost the groups.
                groups_ready = False
                logger.warning("event bus unavailable, retrying", extra={"reason": str(exc)})
                self._stopping.wait(2)

    def _create_groups(self) -> None:
        for stream in self._handlers:
            try:
                self._redis.xgroup_create(stream, self._group, id="0", mkstream=True)
            except redis.ResponseError as exc:
                if "BUSYGROUP" not in str(exc):
                    raise

    def poll(self, block_ms: int | None = None) -> None:
        for stream in self._handlers:
            self._retry_stale(stream)
        streams = {stream: ">" for stream in self._handlers}
        batches = self._redis.xreadgroup(self._group, self._consumer, streams, count=10, block=block_ms)
        for stream, messages in batches or []:
            for message_id, fields in messages:
                self._process(_text(stream), _text(message_id), fields)

    def _retry_stale(self, stream: str) -> None:
        pending = self._redis.xpending_range(stream, self._group, min="-", max="+", count=20, idle=self._retry_after_ms)
        for entry in pending:
            message_id = _text(entry["message_id"])
            claimed = self._redis.xclaim(
                stream, self._group, self._consumer, min_idle_time=self._retry_after_ms, message_ids=[message_id]
            )
            for claimed_id, fields in claimed:
                if entry["times_delivered"] >= MAX_DELIVERIES:
                    self._dead_letter(stream, _text(claimed_id), fields)
                else:
                    self._process(stream, _text(claimed_id), fields)

    def _process(self, stream: str, message_id: str, fields: dict) -> None:
        try:
            event = Event.model_validate_json(_field(fields))
        except ValueError:
            logger.error("unreadable event", extra={"stream": stream, "message_id": message_id})
            self._dead_letter(stream, message_id, fields)
            return
        try:
            handle(self._handlers[stream], event)
        except Exception:
            # Not acknowledged, so it is delivered again after the retry delay.
            logger.exception("event handler failed", extra={"event_type": event.event_type, "event_id": event.event_id})
            return
        self._redis.xack(stream, self._group, message_id)

    def _dead_letter(self, stream: str, message_id: str, fields: dict) -> None:
        entry = {"event": _field(fields), "stream": stream, "subscription": self._group}
        self._redis.xadd(DEAD_LETTER, entry, maxlen=STREAM_LENGTH, approximate=True)
        self._redis.xack(stream, self._group, message_id)
        logger.error("event moved to dead letter", extra={"stream": stream, "message_id": message_id})


def _text(value: bytes | str) -> str:
    return value.decode() if isinstance(value, bytes) else value


def _field(fields: dict) -> str:
    value = fields.get(b"event", fields.get("event", ""))
    return _text(value)

import fakeredis
import pytest

from medinexus_shared.logging import correlation_id_var, get_correlation_id
from medinexus_shared.messaging.bus import MAX_DELIVERIES
from medinexus_shared.messaging.redis_bus import DEAD_LETTER, PREFIX, RedisStreamsEventBus
from medinexus_shared.schemas import Event, EventType

TYPE = EventType.DOCUMENT_UPLOADED


@pytest.fixture
def redis():
    return fakeredis.FakeRedis()


def subscribed(redis, name, handler):
    bus = RedisStreamsEventBus(redis, name, retry_after_ms=0)
    bus.subscribe(TYPE, handler)
    bus._create_groups()
    return bus


def test_each_subscription_gets_the_event_once_with_its_correlation_id(redis):
    seen = []
    buses = [subscribed(redis, name, lambda e, n=name: seen.append((n, get_correlation_id()))) for name in ("a", "b")]
    reset = correlation_id_var.set("request-1234")
    buses[0].publish(Event(event_type=TYPE, producer="test"))
    correlation_id_var.reset(reset)
    for bus in buses * 2:
        bus.poll()
    assert sorted(seen) == [("a", "request-1234"), ("b", "request-1234")]


def test_failed_event_is_retried(redis):
    calls = []

    def handler(event):
        calls.append(event.event_id)
        if len(calls) == 1:
            raise RuntimeError("temporary")

    bus = subscribed(redis, "a", handler)
    bus.publish(Event(event_type=TYPE, producer="test"))
    for _ in range(3):
        bus.poll()
    assert len(calls) == 2
    assert calls[0] == calls[1]


def test_event_that_keeps_failing_is_dead_lettered(redis):
    calls = []

    def handler(event):
        calls.append(event)
        raise RuntimeError("permanent")

    bus = subscribed(redis, "a", handler)
    bus.publish(Event(event_type=TYPE, producer="test"))
    for _ in range(MAX_DELIVERIES + 3):
        bus.poll()
    assert len(calls) == MAX_DELIVERIES
    assert redis.xlen(DEAD_LETTER) == 1
    assert redis.xpending(PREFIX + TYPE, "a")["pending"] == 0

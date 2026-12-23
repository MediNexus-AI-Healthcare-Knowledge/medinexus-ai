from ..utilities.settings import BaseServiceSettings
from .bus import EventBus, InMemoryEventBus


def build_event_bus(settings: BaseServiceSettings, subscription: str) -> EventBus:
    if settings.event_bus == "memory":
        return InMemoryEventBus()
    if settings.event_bus == "servicebus":
        from .servicebus_bus import ServiceBusEventBus

        if not settings.servicebus_namespace:
            raise ValueError("SERVICEBUS_NAMESPACE is required when EVENT_BUS=servicebus")
        return ServiceBusEventBus(settings.servicebus_namespace, subscription)

    import redis

    from .redis_bus import RedisStreamsEventBus

    client = redis.Redis.from_url(settings.redis_url.get_secret_value(), socket_timeout=15, health_check_interval=30)
    return RedisStreamsEventBus(client, subscription)

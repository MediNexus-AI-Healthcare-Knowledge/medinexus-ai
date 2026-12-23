"""Redis: conversation memory and rate limits. PostgreSQL stays the source of truth for conversations."""

import json
import logging
import time
import uuid

import redis

from medinexus_shared.schemas import ApiError

logger = logging.getLogger(__name__)
HISTORY_LENGTH = 10
HISTORY_SECONDS = 24 * 3600


class ChatMemory:
    def __init__(self, client: redis.Redis, requests_per_minute: int):
        self._redis = client
        self._limit = requests_per_minute

    def ping(self) -> None:
        self._redis.ping()

    def read(self, conversation_id: uuid.UUID) -> list[dict] | None:
        """Returns None when nothing is stored, so the caller can load the history from the database."""
        try:
            items = self._redis.lrange(self._key(conversation_id), 0, -1)
        except redis.RedisError as exc:
            logger.warning("chat memory unavailable", extra={"reason": str(exc)})
            return None
        return [json.loads(item) for item in items] or None

    def replace(self, conversation_id: uuid.UUID, history: list[dict]) -> None:
        key = self._key(conversation_id)
        try:
            with self._redis.pipeline() as pipe:
                pipe.delete(key)
                pipe.rpush(key, *(json.dumps(turn) for turn in history[-HISTORY_LENGTH:]))
                pipe.expire(key, HISTORY_SECONDS)
                pipe.execute()
        except redis.RedisError as exc:
            logger.warning("chat memory unavailable", extra={"reason": str(exc)})

    def forget(self, conversation_id: uuid.UUID) -> None:
        """The next question reloads the history from the database."""
        try:
            self._redis.delete(self._key(conversation_id))
        except redis.RedisError as exc:
            logger.warning("chat memory unavailable", extra={"reason": str(exc)})

    def check_rate(self, user_id: str) -> None:
        key = f"mnx:rate:orchestration:{user_id}:{int(time.time() // 60)}"
        try:
            with self._redis.pipeline() as pipe:
                count, _ = pipe.incr(key).expire(key, 120).execute()
        except redis.RedisError as exc:
            # The gateway limits requests too, so a Redis outage shouldn't stop staff from working.
            logger.warning("rate limit not checked", extra={"reason": str(exc)})
            return
        if count > self._limit:
            raise ApiError(429, "too_many_requests", "You've sent many questions in a short time. Wait a minute.")

    @staticmethod
    def _key(conversation_id: uuid.UUID) -> str:
        return f"mnx:chat:{conversation_id}"

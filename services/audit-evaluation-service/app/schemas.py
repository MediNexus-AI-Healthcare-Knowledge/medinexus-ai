from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: UUID
    event_type: str
    producer: str
    actor_id: str | None
    correlation_id: str
    occurred_at: datetime
    payload: dict[str, Any]


class KnowledgeGapOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    question: str
    reason: str
    status: str
    created_at: datetime


class KnowledgeGapUpdate(BaseModel):
    status: Literal["open", "resolved"]


class DayCount(BaseModel):
    day: date
    count: int


class ActivitySummary(BaseModel):
    """How the assistant was used and how it answered. Days are in UTC."""

    days: int
    answers: int
    per_day: list[DayCount]
    by_outcome: dict[str, int]
    by_intent: dict[str, int]
    median_latency_ms: int | None
    p95_latency_ms: int | None
    events: dict[str, int]
    open_knowledge_gaps: int

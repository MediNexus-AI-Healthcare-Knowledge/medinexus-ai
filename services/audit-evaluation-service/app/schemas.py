from datetime import datetime
from typing import Any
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

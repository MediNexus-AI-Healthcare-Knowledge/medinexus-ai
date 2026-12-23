from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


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


class ChainCheck(BaseModel):
    """Whether the audit trail is unchanged since it was written."""

    intact: bool
    checked: int
    broken_at: int | None
    last_hash: str


Text = Annotated[str, StringConstraints(max_length=20_000)]


class EvaluationSample(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    answer: Text
    outcome: str = Field(max_length=40)
    expected_outcome: str = Field(max_length=40)
    reference: Text = Field(default="", description="The correct answer")
    contexts: list[Text] = Field(default=[], max_length=50, description="The passages that were found, best first")
    sections: list[str] = Field(default=[], max_length=50, description="Document and section of each passage")
    reference_sections: list[str] = Field(default=[], max_length=50, description="Sections that hold the answer")
    trace_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


class EvaluationInput(BaseModel):
    dataset: str = Field(min_length=1, max_length=100)
    answered_by: str = Field(min_length=1, max_length=200, description="The model that wrote the answers")
    samples: list[EvaluationSample] = Field(min_length=1, max_length=200)


class EvaluationRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset: str
    answered_by: str
    judge: str | None
    sample_count: int
    status: Literal["running", "completed", "failed"]
    error: str | None
    averages: dict[str, float]
    created_at: datetime
    finished_at: datetime | None


class EvaluationResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    position: int
    question: str
    answer: str
    outcome: str
    expected_outcome: str
    scores: dict[str, float | None]


class EvaluationRunDetail(EvaluationRunOut):
    results: list[EvaluationResultOut]

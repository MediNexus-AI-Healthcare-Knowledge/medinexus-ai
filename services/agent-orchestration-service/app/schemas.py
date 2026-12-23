from datetime import date, datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Intent(StrEnum):
    KNOWLEDGE = "knowledge"
    DOCUMENT = "document"
    RESEARCH = "research"
    CLAIMS = "claims"
    AUTHORIZATION = "authorization"
    CLINICAL_DECISION = "clinical_decision"


class Outcome(StrEnum):
    ANSWERED = "answered"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    NEEDS_PROFESSIONAL = "needs_professional"
    NOT_AVAILABLE = "not_available"
    BLOCKED = "blocked"


class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    conversation_id: UUID | None = None


class Citation(BaseModel):
    number: int
    document_id: str
    version_id: str
    version_number: int
    title: str
    category: str
    section: str | None
    page_start: int
    page_end: int
    effective_date: date
    review_overdue: bool
    excerpt: str


class TraceStep(BaseModel):
    agent: str
    action: str
    duration_ms: int
    details: dict = {}


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    intent: Intent | None = None
    outcome: Outcome | None = None
    generated_by: str | None = None
    citations: list[Citation] | None = None
    notices: list[str] | None = None
    trace: list[TraceStep] | None = None


class ChatResponse(BaseModel):
    conversation_id: UUID
    message: MessageOut


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    updated_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class FeedbackRequest(BaseModel):
    rating: Literal["up", "down"]
    comment: str | None = Field(default=None, max_length=1000)

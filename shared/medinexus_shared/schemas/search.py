"""Contract between the Agent Orchestration and Knowledge services."""

from datetime import date

from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    top_k: int = Field(default=6, ge=1, le=20)
    categories: list[str] | None = None
    departments: list[str] | None = None


class SearchHit(BaseModel):
    chunk_id: str
    document_id: str
    version_id: str
    version_number: int
    title: str
    category: str
    department: str
    section: str | None = None
    page_start: int
    page_end: int
    content: str
    effective_date: date
    review_date: date | None = None
    review_overdue: bool = False
    score: float


class SearchResponse(BaseModel):
    query: str
    hits: list[SearchHit]

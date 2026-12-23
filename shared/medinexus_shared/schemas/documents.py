"""Contract between the Document and Knowledge services."""

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field

from ..security.roles import Role


class ProcessingStatus(StrEnum):
    UPLOADED = "uploaded"
    EXTRACTING = "extracting"
    EXTRACTED = "extracted"
    INDEXED = "indexed"
    FAILED = "failed"


class ApprovalStatus(StrEnum):
    DRAFT = "draft"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class DocumentMetadata(BaseModel):
    document_id: str
    version_id: str
    version_number: int
    title: str
    category: str
    department: str
    allowed_roles: list[Role]
    effective_date: date
    review_date: date | None = None
    expiry_date: date | None = None
    superseded_on: date | None = None
    approval_status: ApprovalStatus
    storage_ref: str

    @property
    def valid_until(self) -> date:
        """The first day on which this version must no longer be used."""
        ends = [d for d in (self.expiry_date, self.superseded_on) if d]
        return min(ends) if ends else date(9999, 12, 31)


class ExtractedPage(BaseModel):
    page_number: int
    text: str


class DocumentContent(BaseModel):
    metadata: DocumentMetadata
    pages: list[ExtractedPage]


class ProcessingStatusUpdate(BaseModel):
    status: ProcessingStatus
    chunk_count: int | None = Field(default=None, ge=0)
    error: str | None = Field(default=None, max_length=500)

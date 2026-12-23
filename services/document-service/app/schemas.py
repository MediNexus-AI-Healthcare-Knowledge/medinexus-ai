from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from medinexus_shared.schemas import ApprovalStatus, ProcessingStatus
from medinexus_shared.security import Role


class Category(StrEnum):
    CLINICAL_GUIDELINE = "clinical_guideline"
    MEDICAL_POLICY = "medical_policy"
    SOP = "sop"
    INTERNAL_DOCUMENT = "internal_document"


class VersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version_number: int
    effective_date: date
    review_date: date | None
    expiry_date: date | None
    superseded_on: date | None
    processing_status: ProcessingStatus
    processing_error: str | None
    chunk_count: int | None
    page_count: int | None
    approval_status: ApprovalStatus
    approval_note: str | None
    file_name: str
    size_bytes: int
    uploaded_by: str
    uploaded_at: datetime
    is_current: bool = False


class DocumentOut(BaseModel):
    id: UUID
    title: str
    category: Category
    department: str
    allowed_roles: list[Role]
    created_at: datetime
    versions: list[VersionOut]


class DocumentPage(BaseModel):
    items: list[DocumentOut]
    total: int

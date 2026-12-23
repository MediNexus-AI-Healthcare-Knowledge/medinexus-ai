from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ApprovalState = Literal["pending", "approved", "rejected"]


class ApprovalRequest(BaseModel):
    subject_type: Literal["document_version"]
    subject_id: UUID
    title: str = Field(min_length=1, max_length=300)


class ApprovalDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    comment: str | None = Field(default=None, max_length=500)


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    subject_type: str
    subject_id: str
    title: str
    status: ApprovalState
    requested_by: str
    requested_by_name: str
    requested_at: datetime
    decided_by_name: str | None
    decided_at: datetime | None
    comment: str | None

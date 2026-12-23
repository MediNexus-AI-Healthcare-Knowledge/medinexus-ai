from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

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


class CaseStatus(StrEnum):
    DRAFT = "draft"
    SUBMITTING = "submitting"
    PENDING = "pending"
    NEEDS_INFORMATION = "needs_information"
    APPROVED = "approved"
    DENIED = "denied"


def _not_in_future(value: date) -> date:
    if value > datetime.now(UTC).date():
        raise ValueError("the date of service is in the future")
    return value


# Only made-up member references are accepted, so that nobody enters a real one by mistake.
MemberReference = Annotated[
    str, StringConstraints(pattern=r"^TEST-\d{4,10}$"), Field(description="Synthetic only: TEST- and 4 to 10 digits")
]
ServiceCode = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9]{5}$")]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class CaseInput(BaseModel):
    member_reference: MemberReference
    service_code: ServiceCode
    description: Description
    conversation_id: UUID | None = None


class ClaimInput(CaseInput):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    date_of_service: Annotated[date, AfterValidator(_not_in_future)]
    authorization_number: str | None = Field(default=None, max_length=50)


class AuthorizationInput(CaseInput):
    urgent: bool = False
    supporting_information: str = Field(default="", max_length=4000)


class ClaimUpdate(BaseModel):
    """Adds what the payer asked for."""

    authorization_number: str = Field(min_length=1, max_length=50)


class AuthorizationUpdate(BaseModel):
    """Adds what the payer asked for."""

    supporting_information: str = Field(min_length=1, max_length=4000)


class CaseEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: CaseStatus
    note: str | None
    actor: str
    created_at: datetime


class CaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    number: str
    status: CaseStatus
    status_reason: str | None
    member_reference: str
    service_code: str
    description: str
    payer_reference: str | None
    created_by_name: str
    created_at: datetime
    updated_at: datetime
    history: list[CaseEventOut] = []


class ClaimOut(CaseOut):
    amount: Decimal
    date_of_service: date
    authorization_number: str | None


class AuthorizationOut(CaseOut):
    urgent: bool
    supporting_information: str

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Index, MetaData, Numeric, String, Text, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from medinexus_shared.utilities.database import UtcDateTime, utcnow

SCHEMA = "workflow"


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (
        # One open request per subject, enforced by the database so that two clicks can't create two.
        Index(
            "uq_open_approval",
            "subject_type",
            "subject_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
            sqlite_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    subject_type: Mapped[str] = mapped_column(String(50))
    subject_id: Mapped[str] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    requested_by: Mapped[str] = mapped_column(String(200))
    requested_by_name: Mapped[str] = mapped_column(String(200))
    requested_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    decided_by: Mapped[str | None] = mapped_column(String(200))
    decided_by_name: Mapped[str | None] = mapped_column(String(200))
    decided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    comment: Mapped[str | None] = mapped_column(String(500))


class CaseColumns:
    """What claims and prior authorization requests have in common."""

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    number: Mapped[str] = mapped_column(String(20), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    status_reason: Mapped[str | None] = mapped_column(String(500))
    member_reference: Mapped[str] = mapped_column(String(30), index=True)
    service_code: Mapped[str] = mapped_column(String(10))
    description: Mapped[str] = mapped_column(String(300))
    payer_reference: Mapped[str | None] = mapped_column(String(50))
    # Set when the case was started in the chat, so that the payer's decision can be reported there.
    conversation_id: Mapped[str | None] = mapped_column(String(50))
    created_by: Mapped[str] = mapped_column(String(200))
    created_by_name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    submitted_by: Mapped[str | None] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class Claim(CaseColumns, Base):
    __tablename__ = "claims"

    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    date_of_service: Mapped[date]
    authorization_number: Mapped[str | None] = mapped_column(String(50))


class PriorAuthorization(CaseColumns, Base):
    __tablename__ = "prior_authorizations"

    urgent: Mapped[bool] = mapped_column(default=False)
    supporting_information: Mapped[str] = mapped_column(Text, default="")


class WorkflowEvent(Base):
    """The history of a case. Rows are only ever added."""

    __tablename__ = "workflow_events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(500))
    actor: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

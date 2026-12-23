import uuid
from datetime import date, datetime

from sqlalchemy import ForeignKey, MetaData, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from medinexus_shared.schemas import ApprovalStatus, ProcessingStatus
from medinexus_shared.utilities.database import JsonType, UtcDateTime, utcnow

SCHEMA = "documents"


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(50), index=True)
    department: Mapped[str] = mapped_column(String(100), index=True)
    allowed_roles: Mapped[list[str]] = mapped_column(JsonType)
    created_by: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    versions: Mapped[list["DocumentVersion"]] = relationship(
        back_populates="document", order_by="DocumentVersion.version_number", lazy="selectin"
    )


class DocumentVersion(Base):
    __tablename__ = "document_versions"
    __table_args__ = (UniqueConstraint("document_id", "version_number", name="uq_document_version_number"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.documents.id"), index=True)
    version_number: Mapped[int]
    effective_date: Mapped[date]
    review_date: Mapped[date | None]
    expiry_date: Mapped[date | None]
    superseded_on: Mapped[date | None]

    processing_status: Mapped[str] = mapped_column(String(20), default=ProcessingStatus.UPLOADED)
    processing_error: Mapped[str | None] = mapped_column(String(500))
    chunk_count: Mapped[int | None]
    page_count: Mapped[int | None]

    approval_status: Mapped[str] = mapped_column(String(20), default=ApprovalStatus.DRAFT)
    approval_id: Mapped[str | None] = mapped_column(String(50))
    approval_note: Mapped[str | None] = mapped_column(String(500))
    decided_by: Mapped[str | None] = mapped_column(String(200))
    decided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    file_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int]
    content_sha256: Mapped[str] = mapped_column(String(64))
    storage_ref: Mapped[str] = mapped_column(String(500))
    uploaded_by: Mapped[str] = mapped_column(String(200))
    uploaded_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    document: Mapped[Document] = relationship(back_populates="versions")

    @property
    def extracted_ref(self) -> str:
        return f"{self.document_id}/{self.id}/extracted.json"

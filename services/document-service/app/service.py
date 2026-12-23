import hashlib
import json
import logging
import uuid
from datetime import UTC, date, datetime
from pathlib import PurePath

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from medinexus_shared.messaging import EventBus
from medinexus_shared.schemas import (
    ApiError,
    ApprovalStatus,
    DocumentContent,
    DocumentMetadata,
    Event,
    EventType,
    ExtractedPage,
    ProcessingStatus,
    ProcessingStatusUpdate,
)
from medinexus_shared.security import Principal, Role
from medinexus_shared.utilities.database import utcnow

from .adapters import ExtractionError, FileStorage, TextExtractor
from .models import Document, DocumentVersion
from .schemas import Category, DocumentOut, VersionOut

logger = logging.getLogger(__name__)
MANAGERS = (Role.KNOWLEDGE_MANAGER, Role.REVIEWER_ADMIN)
PRODUCER = "document-service"


def today() -> date:
    return datetime.now(UTC).date()


def is_current(version: DocumentVersion, on: date) -> bool:
    ends = [d for d in (version.expiry_date, version.superseded_on) if d]
    return (
        version.approval_status == ApprovalStatus.APPROVED
        and version.effective_date <= on
        and all(on < end for end in ends)
    )


class DocumentService:
    def __init__(
        self, sessions: sessionmaker[Session], storage: FileStorage, extractor: TextExtractor, events: EventBus
    ):
        self._sessions = sessions
        self._storage = storage
        self._extractor = extractor
        self._events = events

    def subscribe(self) -> None:
        self._events.subscribe(EventType.DOCUMENT_UPLOADED, self.extract)
        self._events.subscribe(EventType.APPROVAL_REQUESTED, self.mark_pending)
        self._events.subscribe(EventType.APPROVAL_DECIDED, self.apply_decision)

    # Uploads

    def create_document(
        self, *, title: str, category: Category, department: str, allowed_roles: list[Role], user: Principal, **file
    ) -> DocumentOut:
        digest = hashlib.sha256(file["data"]).hexdigest()
        with self._sessions() as session:
            duplicate = session.scalar(select(DocumentVersion).where(DocumentVersion.content_sha256 == digest).limit(1))
            if duplicate:
                raise ApiError(
                    409, "duplicate_file", f'This file was already uploaded as "{duplicate.document.title}".'
                )
            document = Document(
                id=uuid.uuid4(),
                title=title,
                category=category,
                department=department,
                allowed_roles=[r.value for r in allowed_roles],
                created_by=user.id,
            )
            session.add(document)
            return self._add_version(session, document, 1, digest, user, **file)

    def add_version(self, document_id: uuid.UUID, user: Principal, **file) -> DocumentOut:
        digest = hashlib.sha256(file["data"]).hexdigest()
        with self._sessions() as session:
            document = self._get(session, document_id)
            if any(v.content_sha256 == digest for v in document.versions):
                raise ApiError(409, "duplicate_file", "This file is already a version of the document.")
            number = max(v.version_number for v in document.versions) + 1
            return self._add_version(session, document, number, digest, user, **file)

    def _add_version(
        self,
        session: Session,
        document: Document,
        number: int,
        digest: str,
        user: Principal,
        *,
        data: bytes,
        file_name: str,
        content_type: str,
        effective_date: date,
        review_date: date | None,
        expiry_date: date | None,
    ) -> DocumentOut:
        version_id = uuid.uuid4()
        storage_ref = f"{document.id}/{version_id}/original{PurePath(file_name).suffix.lower()}"
        # The file goes first. A stray file is harmless, but a record without a file is not.
        self._storage.save(storage_ref, data, content_type)
        document.versions.append(
            DocumentVersion(
                id=version_id,
                version_number=number,
                effective_date=effective_date,
                review_date=review_date,
                expiry_date=expiry_date,
                processing_status=ProcessingStatus.UPLOADED,
                approval_status=ApprovalStatus.DRAFT,
                file_name=file_name,
                content_type=content_type,
                size_bytes=len(data),
                content_sha256=digest,
                storage_ref=storage_ref,
                uploaded_by=user.id,
            )
        )
        try:
            session.commit()
        except IntegrityError as exc:
            raise ApiError(409, "version_conflict", "Someone else just added a version. Try again.") from exc
        self._publish(EventType.DOCUMENT_UPLOADED, document.id, version_id, user.id)
        return self._describe(document, user)

    def reprocess(self, document_id: uuid.UUID, version_id: uuid.UUID, user: Principal) -> DocumentOut:
        with self._sessions() as session:
            version = self._get_version(session, document_id, version_id)
            version.processing_status = ProcessingStatus.UPLOADED
            version.processing_error = None
            session.commit()
            self._publish(EventType.DOCUMENT_UPLOADED, document_id, version_id, user.id)
            return self._describe(version.document, user)

    # Reads

    def list_documents(
        self, user: Principal, category: Category | None, search: str | None, limit: int, offset: int
    ) -> tuple[list[DocumentOut], int]:
        query = select(Document).order_by(Document.created_at.desc())
        if category:
            query = query.where(Document.category == category)
        if search:
            query = query.where(Document.title.icontains(search, autoescape=True))
        with self._sessions() as session:
            visible = [d for d in (self._describe(doc, user) for doc in session.scalars(query)) if d.versions]
        return visible[offset : offset + limit], len(visible)

    def get_document(self, document_id: uuid.UUID, user: Principal) -> DocumentOut:
        with self._sessions() as session:
            described = self._describe(self._get(session, document_id), user)
        if not described.versions:
            # The same answer as for a missing document, so its existence isn't revealed.
            raise ApiError(404, "document_not_found", "There is no such document.")
        return described

    def read_file(self, document_id: uuid.UUID, version_id: uuid.UUID, user: Principal) -> tuple[bytes, str, str]:
        if version_id not in [v.id for v in self.get_document(document_id, user).versions]:
            raise ApiError(404, "document_not_found", "There is no such document.")
        with self._sessions() as session:
            version = self._get_version(session, document_id, version_id)
        return self._storage.read(version.storage_ref), version.content_type, version.file_name

    def _describe(self, document: Document, user: Principal) -> DocumentOut:
        """Managers see every version. Everyone else sees current versions that their role may read."""
        now = today()
        versions = []
        may_read = any(role.value in document.allowed_roles for role in user.roles)
        for version in document.versions:
            current = is_current(version, now)
            if user.has_any(*MANAGERS) or (may_read and current):
                versions.append(VersionOut.model_validate(version).model_copy(update={"is_current": current}))
        return DocumentOut(
            id=document.id,
            title=document.title,
            category=document.category,
            department=document.department,
            allowed_roles=document.allowed_roles,
            created_at=document.created_at,
            versions=versions,
        )

    # Used by the Knowledge Service

    def get_content(self, document_id: uuid.UUID, version_id: uuid.UUID) -> DocumentContent:
        with self._sessions() as session:
            version = self._get_version(session, document_id, version_id)
            document = version.document
        if version.processing_status not in (ProcessingStatus.EXTRACTED, ProcessingStatus.INDEXED):
            raise ApiError(409, "not_extracted", "The document's text hasn't been extracted.")
        pages = [ExtractedPage(**page) for page in json.loads(self._storage.read(version.extracted_ref))]
        metadata = DocumentMetadata(
            document_id=str(document.id),
            version_id=str(version.id),
            version_number=version.version_number,
            title=document.title,
            category=document.category,
            department=document.department,
            allowed_roles=document.allowed_roles,
            effective_date=version.effective_date,
            review_date=version.review_date,
            expiry_date=version.expiry_date,
            superseded_on=version.superseded_on,
            approval_status=version.approval_status,
            storage_ref=version.storage_ref,
        )
        return DocumentContent(metadata=metadata, pages=pages)

    def update_processing(self, document_id: uuid.UUID, version_id: uuid.UUID, update: ProcessingStatusUpdate) -> None:
        with self._sessions() as session:
            version = self._get_version(session, document_id, version_id)
            version.processing_status = update.status
            version.processing_error = update.error
            if update.chunk_count is not None:
                version.chunk_count = update.chunk_count
            session.commit()

    # Event handlers

    def extract(self, event: Event) -> None:
        document_id, version_id = (uuid.UUID(event.payload[k]) for k in ("document_id", "version_id"))
        with self._sessions() as session:
            version = self._get_version(session, document_id, version_id)
            if version.processing_status in (ProcessingStatus.INDEXED, ProcessingStatus.FAILED):
                return  # A repeated event for finished work.
            if version.processing_status != ProcessingStatus.EXTRACTED:
                version.processing_status = ProcessingStatus.EXTRACTING
                session.commit()
                try:
                    pages = self._extractor.extract(self._storage.read(version.storage_ref), version.content_type)
                    if not any(page.text.strip() for page in pages):
                        raise ExtractionError("No text was found in the file.")
                except ExtractionError as exc:
                    version.processing_status = ProcessingStatus.FAILED
                    version.processing_error = str(exc)
                    session.commit()
                    logger.warning("extraction failed", extra={"version_id": str(version_id), "reason": str(exc)})
                    return
                body = json.dumps([page.model_dump() for page in pages]).encode()
                self._storage.save(version.extracted_ref, body, "application/json")
                version.page_count = len(pages)
                version.processing_status = ProcessingStatus.EXTRACTED
                session.commit()
        self._publish(EventType.DOCUMENT_PROCESSED, document_id, version_id, event.actor_id, reason="content")

    def mark_pending(self, event: Event) -> None:
        with self._sessions() as session:
            version = self._subject(session, event)
            # A decision can arrive before its request, because they are separate topics.
            if version is None or version.approval_id == event.payload["approval_id"]:
                return
            if version.approval_status in (ApprovalStatus.DRAFT, ApprovalStatus.REJECTED):
                version.approval_status = ApprovalStatus.PENDING
                version.approval_id = event.payload["approval_id"]
                version.approval_note = None
                session.commit()

    def apply_decision(self, event: Event) -> None:
        with self._sessions() as session:
            version = self._subject(session, event)
            if version is None or version.approval_status == ApprovalStatus.APPROVED:
                changed = [version] if version else []  # Repeated event: refresh the index again to be safe.
            else:
                changed = self._decide(session, version, event)
            targets = [(v.document_id, v.id) for v in changed]
        for document_id, version_id in targets:
            self._publish(EventType.DOCUMENT_PROCESSED, document_id, version_id, event.actor_id, reason="metadata")

    def _decide(self, session: Session, version: DocumentVersion, event: Event) -> list[DocumentVersion]:
        decided_by = event.payload["decided_by"]
        version.approval_id = event.payload["approval_id"]
        version.decided_by = decided_by
        version.decided_at = utcnow()
        version.approval_note = event.payload.get("comment")
        changed = [version]
        if decided_by == version.uploaded_by:
            version.approval_status = ApprovalStatus.DRAFT
            version.approval_note = "Not approved: the reviewer uploaded this version. Ask someone else to review it."
        elif event.payload["decision"] == "approved":
            version.approval_status = ApprovalStatus.APPROVED
            # Older versions are announced first. The index may briefly miss the document, but it never
            # serves two versions side by side.
            changed = [*self._supersede(version), version]
        else:
            version.approval_status = ApprovalStatus.REJECTED
        session.commit()
        return changed

    @staticmethod
    def _supersede(approved: DocumentVersion) -> list[DocumentVersion]:
        """Close older versions on the day the newer one takes effect, and never earlier."""
        changed = []
        for other in approved.document.versions:
            if other.id == approved.id or other.approval_status != ApprovalStatus.APPROVED:
                continue
            older, newer = sorted((other, approved), key=lambda v: v.version_number)
            if older.superseded_on is None or newer.effective_date < older.superseded_on:
                older.superseded_on = newer.effective_date
                if older is other:
                    changed.append(older)
        return changed

    # Helpers

    @staticmethod
    def _subject(session: Session, event: Event) -> DocumentVersion | None:
        if event.payload.get("subject_type") != "document_version":
            return None
        try:
            version = session.get(DocumentVersion, uuid.UUID(event.payload["subject_id"]))
        except ValueError:
            version = None
        if version is None:
            logger.warning("approval for an unknown document version", extra={"event_id": event.event_id})
        return version

    @staticmethod
    def _get(session: Session, document_id: uuid.UUID) -> Document:
        document = session.get(Document, document_id)
        if document is None:
            raise ApiError(404, "document_not_found", "There is no such document.")
        return document

    @staticmethod
    def _get_version(session: Session, document_id: uuid.UUID, version_id: uuid.UUID) -> DocumentVersion:
        version = session.get(DocumentVersion, version_id)
        if version is None or version.document_id != document_id:
            raise ApiError(404, "document_not_found", "There is no such document.")
        return version

    def _publish(self, event_type: EventType, document_id, version_id, actor: str | None, **extra) -> None:
        payload = {"document_id": str(document_id), "version_id": str(version_id), **extra}
        self._events.publish(Event(event_type=event_type, producer=PRODUCER, actor_id=actor, payload=payload))

from datetime import date
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from pydantic import AfterValidator, StringConstraints

from medinexus_shared.schemas import DocumentContent, ProcessingStatusUpdate
from medinexus_shared.security import ALL_USER_ROLES, Principal, Role, current_principal, require_roles
from medinexus_shared.utilities.app import ERROR_RESPONSES

from .schemas import Category, DocumentOut, DocumentPage
from .service import MANAGERS, DocumentService
from .validation import check_dates, check_file

router = APIRouter(prefix="/api/v1/documents", responses=ERROR_RESPONSES)


def _no_service_role(roles: list[Role]) -> list[Role]:
    if Role.SERVICE in roles:
        raise ValueError("'service' is not a user role")
    return sorted(set(roles))


Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300), Form()]
Department = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100), Form()]
AllowedRoles = Annotated[list[Role], AfterValidator(_no_service_role), Form(min_length=1)]


def get_service(request: Request) -> DocumentService:
    return request.app.state.documents


def uploaded_file(
    request: Request,
    file: Annotated[UploadFile, File(description="PDF, .txt or .md")],
    effective_date: Annotated[date, Form()],
    review_date: Annotated[date | None, Form()] = None,
    expiry_date: Annotated[date | None, Form()] = None,
) -> dict:
    check_dates(effective_date, review_date, expiry_date)
    limit = request.app.state.settings.max_upload_mb
    data = file.file.read(limit * 1024 * 1024 + 1)
    name, content_type = check_file(file.filename, data, limit)
    return {
        "data": data,
        "file_name": name,
        "content_type": content_type,
        "effective_date": effective_date,
        "review_date": review_date,
        "expiry_date": expiry_date,
    }


@router.post("", status_code=202, tags=["documents"], summary="Upload a new document")
def upload(
    title: Title,
    category: Annotated[Category, Form()],
    department: Department,
    allowed_roles: AllowedRoles = ALL_USER_ROLES,
    file: dict = Depends(uploaded_file),
    user: Principal = Depends(require_roles(*MANAGERS)),
    service: DocumentService = Depends(get_service),
) -> DocumentOut:
    """Accepts the file and processes it in the background. Poll the document to follow `processing_status`."""
    return service.create_document(
        title=title, category=category, department=department, allowed_roles=allowed_roles, user=user, **file
    )


@router.post("/{document_id}/versions", status_code=202, tags=["documents"], summary="Upload a new version")
def upload_version(
    document_id: UUID,
    file: dict = Depends(uploaded_file),
    user: Principal = Depends(require_roles(*MANAGERS)),
    service: DocumentService = Depends(get_service),
) -> DocumentOut:
    return service.add_version(document_id, user, **file)


@router.get("", tags=["documents"], summary="List documents the user may read")
def list_documents(
    category: Category | None = None,
    search: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    user: Principal = Depends(current_principal),
    service: DocumentService = Depends(get_service),
) -> DocumentPage:
    items, total = service.list_documents(user, category, search, limit, offset)
    return DocumentPage(items=items, total=total)


@router.get("/{document_id}", tags=["documents"], summary="One document with its versions")
def get_document(
    document_id: UUID, user: Principal = Depends(current_principal), service: DocumentService = Depends(get_service)
) -> DocumentOut:
    return service.get_document(document_id, user)


@router.get(
    "/{document_id}/versions/{version_id}/file",
    tags=["documents"],
    summary="Download the original file",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}, "description": "The file"}},
)
def download(
    document_id: UUID,
    version_id: UUID,
    user: Principal = Depends(current_principal),
    service: DocumentService = Depends(get_service),
) -> Response:
    data, content_type, name = service.read_file(document_id, version_id, user)
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
        "X-Content-Type-Options": "nosniff",
    }
    return Response(data, media_type=content_type, headers=headers)


@router.post(
    "/{document_id}/versions/{version_id}/reprocess", status_code=202, tags=["documents"], summary="Process again"
)
def reprocess(
    document_id: UUID,
    version_id: UUID,
    user: Principal = Depends(require_roles(*MANAGERS)),
    service: DocumentService = Depends(get_service),
) -> DocumentOut:
    return service.reprocess(document_id, version_id, user)


@router.get("/{document_id}/versions/{version_id}/content", tags=["internal"], summary="Extracted text (services only)")
def content(
    document_id: UUID,
    version_id: UUID,
    _: Principal = Depends(require_roles(Role.SERVICE)),
    service: DocumentService = Depends(get_service),
) -> DocumentContent:
    return service.get_content(document_id, version_id)


@router.put(
    "/{document_id}/versions/{version_id}/processing-status",
    status_code=204,
    tags=["internal"],
    summary="Report indexing progress (services only)",
)
def processing_status(
    document_id: UUID,
    version_id: UUID,
    body: ProcessingStatusUpdate,
    _: Principal = Depends(require_roles(Role.SERVICE)),
    service: DocumentService = Depends(get_service),
) -> None:
    service.update_processing(document_id, version_id, body)

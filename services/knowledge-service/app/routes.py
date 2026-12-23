from fastapi import APIRouter, Depends, Request

from medinexus_shared.schemas import SearchRequest, SearchResponse
from medinexus_shared.security import ALL_USER_ROLES, Principal, require_roles
from medinexus_shared.utilities.app import ERROR_RESPONSES

router = APIRouter(prefix="/api/v1", responses=ERROR_RESPONSES)


@router.post("/search", tags=["search"], summary="Search approved, current documents")
def search(
    body: SearchRequest, request: Request, user: Principal = Depends(require_roles(*ALL_USER_ROLES))
) -> SearchResponse:
    """Runs as the signed-in user. Results only ever include documents that one of the user's roles may read."""
    return request.app.state.knowledge.search(body, user)

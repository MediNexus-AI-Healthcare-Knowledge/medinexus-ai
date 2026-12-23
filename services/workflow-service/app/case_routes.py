from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from medinexus_shared.security import Principal, require_roles
from medinexus_shared.utilities.app import ERROR_RESPONSES

from .cases import AUTHORIZATIONS, CLAIMS, CaseKind, CaseService
from .schemas import AuthorizationInput, AuthorizationUpdate, CaseInput, CaseStatus, ClaimInput, ClaimUpdate


def build_router(kind: CaseKind, input_type: type[CaseInput], update_type: type[BaseModel]) -> APIRouter:
    router = APIRouter(prefix=f"/api/v1/{kind.path}", tags=[kind.path], responses=ERROR_RESPONSES)
    allowed = require_roles(*kind.roles)
    output = kind.output

    def service(request: Request) -> CaseService:
        return request.app.state.cases[kind.name]

    @router.post("", status_code=201, summary=f"Start a {kind.label} as a draft")
    def create(body: input_type, user: Principal = Depends(allowed), cases: CaseService = Depends(service)) -> output:
        return cases.create(body, user)

    @router.get("", summary=f"List each {kind.label}, newest first")
    def list_cases(
        status: CaseStatus | None = None,
        number: Annotated[str | None, Query(max_length=20)] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        _: Principal = Depends(allowed),
        cases: CaseService = Depends(service),
    ) -> list[output]:
        """The history is left out here. Read one case to get it."""
        return cases.list(status, number, limit)

    @router.get("/summary", summary=f"How many of each {kind.label} status there are")
    def summary(_: Principal = Depends(allowed), cases: CaseService = Depends(service)) -> dict[CaseStatus, int]:
        return cases.count_by_status()

    @router.get("/{case_id}", summary=f"One {kind.label} with its history")
    def get(case_id: UUID, _: Principal = Depends(allowed), cases: CaseService = Depends(service)) -> output:
        return cases.get(case_id)

    @router.patch("/{case_id}", summary="Add information before submitting")
    def add_information(
        case_id: UUID, body: update_type, user: Principal = Depends(allowed), cases: CaseService = Depends(service)
    ) -> output:
        return cases.add_information(case_id, body, user)

    @router.post("/{case_id}/submit", summary="Send to the payer")
    def submit(case_id: UUID, user: Principal = Depends(allowed), cases: CaseService = Depends(service)) -> output:
        """Call this only when a person has confirmed it."""
        return cases.submit(case_id, user)

    @router.post("/{case_id}/refresh", summary="Ask the payer for the current status")
    def refresh(case_id: UUID, _: Principal = Depends(allowed), cases: CaseService = Depends(service)) -> output:
        return cases.refresh(case_id)

    return router


claims_router = build_router(CLAIMS, ClaimInput, ClaimUpdate)
authorizations_router = build_router(AUTHORIZATIONS, AuthorizationInput, AuthorizationUpdate)

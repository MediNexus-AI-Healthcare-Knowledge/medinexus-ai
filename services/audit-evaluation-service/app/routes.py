from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from medinexus_shared.schemas import ApiError, EventType
from medinexus_shared.security import Principal, Role, require_roles
from medinexus_shared.utilities.app import ERROR_RESPONSES
from medinexus_shared.utilities.database import get_session

from .models import AuditEvent, KnowledgeGap
from .schemas import ActivitySummary, AuditEventOut, KnowledgeGapOut, KnowledgeGapUpdate
from .summary import summarize

router = APIRouter(prefix="/api/v1", tags=["audit"], responses=ERROR_RESPONSES)
Limit = Annotated[int, Query(ge=1, le=500)]


@router.get("/audit-events", summary="The audit trail, newest first")
def audit_events(
    event_type: EventType | None = None,
    actor_id: str | None = None,
    correlation_id: str | None = None,
    limit: Limit = 100,
    _: Principal = Depends(require_roles(Role.REVIEWER_ADMIN)),
    session: Session = Depends(get_session),
) -> list[AuditEventOut]:
    query = select(AuditEvent).order_by(AuditEvent.occurred_at.desc()).limit(limit)
    if event_type:
        query = query.where(AuditEvent.event_type == event_type)
    if actor_id:
        query = query.where(AuditEvent.actor_id == actor_id)
    if correlation_id:
        query = query.where(AuditEvent.correlation_id == correlation_id)
    return [AuditEventOut.model_validate(event) for event in session.scalars(query)]


@router.get("/audit-events/summary", summary="Use and results of the assistant over the last days")
def activity_summary(
    days: Annotated[int, Query(ge=1, le=90)] = 7,
    _: Principal = Depends(require_roles(Role.REVIEWER_ADMIN)),
    session: Session = Depends(get_session),
) -> ActivitySummary:
    return summarize(session, days)


@router.get("/knowledge-gaps", summary="Questions that approved documents could not answer")
def knowledge_gaps(
    status: Literal["open", "resolved"] | None = None,
    limit: Limit = 100,
    _: Principal = Depends(require_roles(Role.REVIEWER_ADMIN, Role.KNOWLEDGE_MANAGER)),
    session: Session = Depends(get_session),
) -> list[KnowledgeGapOut]:
    query = select(KnowledgeGap).order_by(KnowledgeGap.created_at.desc()).limit(limit)
    if status:
        query = query.where(KnowledgeGap.status == status)
    return [KnowledgeGapOut.model_validate(gap) for gap in session.scalars(query)]


@router.patch("/knowledge-gaps/{gap_id}", summary="Mark a knowledge gap as resolved, or open it again")
def update_knowledge_gap(
    gap_id: UUID,
    body: KnowledgeGapUpdate,
    _: Principal = Depends(require_roles(Role.REVIEWER_ADMIN, Role.KNOWLEDGE_MANAGER)),
    session: Session = Depends(get_session),
) -> KnowledgeGapOut:
    gap = session.get(KnowledgeGap, gap_id)
    if gap is None:
        raise ApiError(404, "gap_not_found", "There is no such knowledge gap.")
    gap.status = body.status
    session.commit()
    return KnowledgeGapOut.model_validate(gap)

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from medinexus_shared.schemas import EventType
from medinexus_shared.security import Principal, Role, require_roles
from medinexus_shared.utilities.app import ERROR_RESPONSES
from medinexus_shared.utilities.database import get_session

from .models import AuditEvent, KnowledgeGap
from .schemas import AuditEventOut, KnowledgeGapOut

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


@router.get("/knowledge-gaps", summary="Questions that approved documents could not answer")
def knowledge_gaps(
    limit: Limit = 100,
    _: Principal = Depends(require_roles(Role.REVIEWER_ADMIN, Role.KNOWLEDGE_MANAGER)),
    session: Session = Depends(get_session),
) -> list[KnowledgeGapOut]:
    query = select(KnowledgeGap).order_by(KnowledgeGap.created_at.desc()).limit(limit)
    return [KnowledgeGapOut.model_validate(gap) for gap in session.scalars(query)]

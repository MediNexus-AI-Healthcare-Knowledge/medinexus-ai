from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from medinexus_shared.schemas import ApiError, Event, EventType
from medinexus_shared.security import Principal, Role, require_roles
from medinexus_shared.utilities.app import ERROR_RESPONSES
from medinexus_shared.utilities.database import get_session, utcnow

from .models import Approval
from .schemas import ApprovalDecision, ApprovalOut, ApprovalRequest, ApprovalState

router = APIRouter(prefix="/api/v1/approvals", tags=["approvals"], responses=ERROR_RESPONSES)
MANAGERS = (Role.KNOWLEDGE_MANAGER, Role.REVIEWER_ADMIN)


def _publish(request: Request, event_type: EventType, approval: Approval, actor: str, **extra) -> None:
    payload = {
        "approval_id": str(approval.id),
        "subject_type": approval.subject_type,
        "subject_id": approval.subject_id,
        **extra,
    }
    request.app.state.events.publish(
        Event(event_type=event_type, producer="workflow-service", actor_id=actor, payload=payload)
    )


@router.post("", status_code=201, summary="Ask for approval")
def request_approval(
    body: ApprovalRequest,
    request: Request,
    user: Principal = Depends(require_roles(*MANAGERS)),
    session: Session = Depends(get_session),
) -> ApprovalOut:
    approval = Approval(
        subject_type=body.subject_type,
        subject_id=str(body.subject_id),
        title=body.title,
        requested_by=user.id,
        requested_by_name=user.name,
    )
    session.add(approval)
    try:
        session.commit()
    except IntegrityError as exc:
        raise ApiError(409, "already_requested", "Approval was already requested and is waiting for review.") from exc
    _publish(request, EventType.APPROVAL_REQUESTED, approval, user.id)
    return ApprovalOut.model_validate(approval)


@router.get("", summary="List approval requests")
def list_approvals(
    status: ApprovalState | None = None,
    _: Principal = Depends(require_roles(*MANAGERS)),
    session: Session = Depends(get_session),
) -> list[ApprovalOut]:
    query = select(Approval).order_by(Approval.requested_at.desc()).limit(200)
    if status:
        query = query.where(Approval.status == status)
    return [ApprovalOut.model_validate(approval) for approval in session.scalars(query)]


@router.post("/{approval_id}/decision", summary="Approve or reject")
def decide(
    approval_id: UUID,
    body: ApprovalDecision,
    request: Request,
    user: Principal = Depends(require_roles(Role.REVIEWER_ADMIN)),
    session: Session = Depends(get_session),
) -> ApprovalOut:
    """A person makes every decision, and nobody can decide their own request."""
    # The row lock makes two reviewers deciding at once take turns.
    approval = session.scalar(select(Approval).where(Approval.id == approval_id).with_for_update())
    if approval is None:
        raise ApiError(404, "approval_not_found", "There is no such approval request.")
    if approval.status != "pending":
        raise ApiError(409, "already_decided", f"This request was already {approval.status}.")
    if approval.requested_by == user.id:
        raise ApiError(403, "own_request", "You can't decide your own request. Ask another reviewer.")
    approval.status = body.decision
    approval.comment = body.comment
    approval.decided_by = user.id
    approval.decided_by_name = user.name
    approval.decided_at = utcnow()
    session.commit()
    _publish(
        request,
        EventType.APPROVAL_DECIDED,
        approval,
        user.id,
        decision=body.decision,
        decided_by=user.id,
        comment=body.comment,
    )
    return ApprovalOut.model_validate(approval)

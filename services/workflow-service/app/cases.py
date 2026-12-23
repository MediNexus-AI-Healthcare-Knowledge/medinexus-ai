"""Claims and prior authorizations. They follow the same steps and differ only in their fields.

draft -> submitted by a person -> pending, needs_information, approved or denied by the payer
"""

import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from pydantic import BaseModel
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from medinexus_shared.messaging import EventBus
from medinexus_shared.schemas import ApiError, Event, EventType
from medinexus_shared.security import Principal, Role
from medinexus_shared.utilities.database import utcnow

from .models import Claim, PriorAuthorization, WorkflowEvent
from .payer import PayerClient, PayerReply
from .schemas import AuthorizationOut, CaseEventOut, CaseInput, CaseOut, CaseStatus, ClaimOut

EDITABLE = (CaseStatus.DRAFT, CaseStatus.NEEDS_INFORMATION)
DECIDED = (CaseStatus.APPROVED, CaseStatus.DENIED)
PAYER = "payer"
STUCK_AFTER = timedelta(minutes=2)


@dataclass(frozen=True)
class CaseKind:
    name: str
    label: str
    path: str
    prefix: str
    model: type[Claim] | type[PriorAuthorization]
    output: type[CaseOut]
    roles: tuple[Role, ...]
    payer_body: Callable[[Claim | PriorAuthorization], dict]


CLAIMS = CaseKind(
    name="claim",
    label="claim",
    path="claims",
    prefix="CLM",
    model=Claim,
    output=ClaimOut,
    roles=(Role.CLAIMS_STAFF, Role.REVIEWER_ADMIN),
    payer_body=lambda c: {
        "amount": float(c.amount),
        "date_of_service": c.date_of_service.isoformat(),
        "authorization_number": c.authorization_number,
    },
)
AUTHORIZATIONS = CaseKind(
    name="prior_authorization",
    label="prior authorization request",
    path="authorizations",
    prefix="PA",
    model=PriorAuthorization,
    output=AuthorizationOut,
    roles=(Role.AUTH_COORDINATOR, Role.REVIEWER_ADMIN),
    payer_body=lambda c: {"urgent": c.urgent, "supporting_information": c.supporting_information},
)


class CaseService:
    def __init__(self, kind: CaseKind, sessions: sessionmaker[Session], payer: PayerClient, events: EventBus):
        self.kind = kind
        self._sessions = sessions
        self._payer = payer
        self._events = events

    def create(self, body: CaseInput, user: Principal) -> CaseOut:
        with self._sessions() as session:
            values = body.model_dump()
            values["conversation_id"] = str(body.conversation_id) if body.conversation_id else None
            case = self.kind.model(
                **values,
                id=uuid.uuid4(),
                number=f"{self.kind.prefix}-{secrets.randbelow(10**8):08d}",
                status=CaseStatus.DRAFT,
                created_by=user.id,
                created_by_name=user.name,
            )
            session.add(case)
            self._record(session, case, user.name, "Draft created")
            session.commit()
            return self._describe(session, case)

    def list(self, status: CaseStatus | None, number: str | None, limit: int) -> list[CaseOut]:
        model = self.kind.model
        query = select(model).order_by(model.created_at.desc()).limit(limit)
        if status:
            query = query.where(model.status == status)
        if number:
            query = query.where(model.number == number.upper())
        with self._sessions() as session:
            return [self.kind.output.model_validate(case) for case in session.scalars(query)]

    def count_by_status(self) -> dict[CaseStatus, int]:
        status = self.kind.model.status
        with self._sessions() as session:
            found = dict(session.execute(select(status, func.count()).group_by(status)).all())
        return {value: found.get(value, 0) for value in CaseStatus}

    def get(self, case_id: uuid.UUID) -> CaseOut:
        with self._sessions() as session:
            return self._describe(session, self._get(session, case_id))

    def add_information(self, case_id: uuid.UUID, body: BaseModel, user: Principal) -> CaseOut:
        with self._sessions() as session:
            case = self._get(session, case_id, lock=True)
            if case.status not in EDITABLE:
                raise ApiError(
                    409, "not_editable", f"This {self.kind.label} can't be changed while it is {case.status}."
                )
            for name, value in body.model_dump().items():
                setattr(case, name, value)
            case.updated_at = utcnow()
            self._record(session, case, user.name, "Information added")
            session.commit()
            return self._describe(session, case)

    def submit(self, case_id: uuid.UUID, user: Principal) -> CaseOut:
        """Sends the case to the payer. Only a person's request reaches this, never an agent's decision."""
        with self._sessions() as session:
            case = self._get(session, case_id)
            before = CaseStatus(case.status)
            self._claim_for_submission(session, case_id)
            session.refresh(case)
            body = {"number": case.number, "service_code": case.service_code, **self.kind.payer_body(case)}
            attempts = session.scalars(
                select(WorkflowEvent.id).where(
                    WorkflowEvent.case_id == case_id, WorkflowEvent.status == CaseStatus.NEEDS_INFORMATION
                )
            ).all()
            session.commit()  # Don't hold a database transaction open while waiting for the payer.
            try:
                # The key changes only after the payer has answered, so a retry never submits twice.
                reply = self._payer.submit(self.kind.path, body, f"{case_id}-{len(attempts)}")
            except ApiError:
                case.status = CaseStatus.DRAFT if before == CaseStatus.SUBMITTING else before
                session.commit()
                raise
            case.submitted_by = user.id
            self._apply(session, case, reply, f"Submitted by {user.name}. {reply.reason}")
            session.commit()
            described = self._describe(session, case)
            self._publish(EventType.APPROVAL_REQUESTED, case, user.id)
            self._publish_decision(case)
            return described

    def refresh(self, case_id: uuid.UUID) -> CaseOut:
        with self._sessions() as session:
            case = self._get(session, case_id)
            if case.status != CaseStatus.PENDING:
                return self._describe(session, case)
            session.commit()
            reply = self._payer.status(case.payer_reference)
            # Take the row again, because another request may have applied the decision meanwhile.
            case = self._get(session, case_id, lock=True)
            changed = case.status == CaseStatus.PENDING and reply.status != CaseStatus.PENDING
            if changed:
                self._apply(session, case, reply, reply.reason)
            session.commit()
            described = self._describe(session, case)
            if changed:
                self._publish_decision(case)
            return described

    # Helpers

    def _claim_for_submission(self, session: Session, case_id: uuid.UUID) -> None:
        """One conditional update, so that of two clicks at the same moment only one goes through."""
        model = self.kind.model
        # A crash between here and the payer's answer leaves "submitting" behind. Let it be tried again later.
        stuck = (model.status == CaseStatus.SUBMITTING) & (model.updated_at < utcnow() - STUCK_AFTER)
        result = session.execute(
            update(model)
            .where(model.id == case_id, or_(model.status.in_(EDITABLE), stuck))
            .values(status=CaseStatus.SUBMITTING, updated_at=utcnow())
        )
        session.commit()
        if result.rowcount == 0:
            raise ApiError(409, "already_submitted", f"This {self.kind.label} was already submitted.")

    def _apply(self, session: Session, case, reply: PayerReply, note: str) -> None:
        case.status = reply.status
        case.status_reason = reply.reason
        case.payer_reference = reply.reference
        case.updated_at = utcnow()
        self._record(session, case, PAYER, note)

    @staticmethod
    def _record(session: Session, case, actor: str, note: str) -> None:
        session.add(WorkflowEvent(case_id=case.id, status=case.status, note=note[:500], actor=actor))

    def _get(self, session: Session, case_id: uuid.UUID, lock: bool = False):
        query = select(self.kind.model).where(self.kind.model.id == case_id).execution_options(populate_existing=True)
        case = session.scalar(query.with_for_update() if lock else query)
        if case is None:
            raise ApiError(404, "case_not_found", f"There is no such {self.kind.label}.")
        return case

    def _describe(self, session: Session, case) -> CaseOut:
        query = select(WorkflowEvent).where(WorkflowEvent.case_id == case.id).order_by(WorkflowEvent.created_at)
        history = [CaseEventOut.model_validate(event) for event in session.scalars(query)]
        return self.kind.output.model_validate(case).model_copy(update={"history": history})

    def _publish_decision(self, case) -> None:
        if case.status in DECIDED:
            extra = {"decision": case.status, "decided_by": PAYER, "comment": case.status_reason}
            self._publish(EventType.APPROVAL_DECIDED, case, None, **extra)

    def _publish(self, event_type: EventType, case, actor: str | None, **extra) -> None:
        payload = {
            "approval_id": str(case.id),
            "subject_type": self.kind.name,
            "subject_id": str(case.id),
            "number": case.number,
            "requested_by": case.created_by,
            "conversation_id": case.conversation_id,
            **extra,
        }
        self._events.publish(Event(event_type=event_type, producer="workflow-service", actor_id=actor, payload=payload))

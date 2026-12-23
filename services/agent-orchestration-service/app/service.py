import logging
import time
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from medinexus_shared.logging import mask_identifiers
from medinexus_shared.messaging import EventBus
from medinexus_shared.schemas import ApiError, Event, EventType
from medinexus_shared.security import Principal
from medinexus_shared.utilities.database import utcnow
from medinexus_shared.utilities.telemetry import detached_span

from . import prompts
from .agents import AgentGraph
from .agents.state import AgentContext, AgentState
from .memory import HISTORY_LENGTH, ChatMemory
from .models import Conversation, Message, MessageFeedback
from .schemas import (
    ChatRequest,
    ChatResponse,
    ConversationDetail,
    ConversationOut,
    FeedbackRequest,
    FeedbackSummary,
    Intent,
    MessageOut,
    Outcome,
    TraceStep,
)

logger = logging.getLogger(__name__)
PRODUCER = "agent-orchestration-service"
CASE_LABELS = {"claim": "claim", "prior_authorization": "prior authorization request"}


class ChatService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        graph: AgentGraph,
        memory: ChatMemory,
        events: EventBus,
        capture_content: bool = False,
    ):
        self._capture_content = capture_content
        self._sessions = sessions
        self._graph = graph
        self._memory = memory
        self._events = events

    def prepare(self, request: ChatRequest, user: Principal) -> list[dict]:
        """Everything that can refuse a request, done before a streamed response starts."""
        self._memory.check_rate(user.id)
        return self._history(request.conversation_id, user) if request.conversation_id else []

    def answer(self, request: ChatRequest, history: list[dict], user: Principal) -> Iterator[TraceStep | ChatResponse]:
        """Yields a step each time an agent finishes, and the saved answer last."""
        started = time.perf_counter()
        # Decided now, so that a case started by an agent can point back to this conversation.
        conversation_id = request.conversation_id or uuid.uuid4()
        asked_at = utcnow()
        state: AgentState = {}
        attributes = {
            "langfuse.trace.name": "chat",
            "langfuse.session.id": str(conversation_id),
            "langfuse.user.id": user.id,
            "langfuse.version": prompts.VERSION,
        }
        with detached_span("chat", agents=True, **attributes) as (chat_span, trace_parent):
            context: AgentContext = {
                "user_token": user.token,
                "conversation_id": str(conversation_id),
                "trace_parent": trace_parent,
            }
            for step, state in self._graph.run(request.question, history, context):  # noqa: B007
                if step:
                    yield step
            response = self._save(request, conversation_id, asked_at, state, user)
            chat_span.set_attributes(
                {
                    "langfuse.trace.metadata.intent": response.message.intent or "none",
                    "langfuse.trace.metadata.outcome": response.message.outcome or "none",
                }
            )
            if self._capture_content:
                chat_span.set_attribute("langfuse.trace.input", mask_identifiers(request.question))
                chat_span.set_attribute("langfuse.trace.output", mask_identifiers(response.message.content))
        turns = [
            {"role": "user", "content": request.question},
            {"role": "assistant", "content": response.message.content},
        ]
        self._memory.replace(response.conversation_id, [*history, *turns])
        self._publish(request.question, response, state, user, round((time.perf_counter() - started) * 1000))
        yield response

    def _history(self, conversation_id: uuid.UUID, user: Principal) -> list[dict]:
        with self._sessions() as session:
            self._own_conversation(session, conversation_id, user)
            cached = self._memory.read(conversation_id)
            if cached is not None:
                return cached
            query = (
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at.desc())
                .limit(HISTORY_LENGTH)
            )
            return [{"role": m.role, "content": m.content} for m in reversed(session.scalars(query).all())]

    def _save(
        self, request: ChatRequest, conversation_id: uuid.UUID, asked_at: datetime, state: AgentState, user: Principal
    ) -> ChatResponse:
        with self._sessions() as session:
            if request.conversation_id:
                conversation = self._own_conversation(session, request.conversation_id, user)
            else:
                title = request.question if len(request.question) <= 80 else request.question[:77] + "..."
                conversation = Conversation(id=conversation_id, user_id=user.id, title=title)
                session.add(conversation)
                session.flush()
            session.add(
                Message(conversation_id=conversation.id, role="user", content=request.question, created_at=asked_at)
            )
            answer = Message(
                id=uuid.uuid4(),
                conversation_id=conversation.id,
                role="assistant",
                content=state["answer"],
                created_at=utcnow(),
                intent=state.get("intent"),
                outcome=state["outcome"],
                generated_by=self._graph.model_name if state.get("citations") else None,
                citations=[c.model_dump(mode="json") for c in state.get("citations", [])],
                notices=state.get("notices", []),
                actions=[a.model_dump(mode="json") for a in state.get("actions", [])],
                trace=[step.model_dump(mode="json") for step in state["trace"]],
            )
            session.add(answer)
            conversation.updated_at = answer.created_at
            session.commit()
            return ChatResponse(conversation_id=conversation.id, message=MessageOut.model_validate(answer))

    def _publish(self, question: str, response: ChatResponse, state: AgentState, user: Principal, elapsed: int) -> None:
        message = response.message
        payloads = {
            EventType.CHAT_COMPLETED: {
                "conversation_id": str(response.conversation_id),
                "message_id": str(message.id),
                "intent": message.intent,
                "outcome": message.outcome,
                "citation_count": len(message.citations or []),
                "latency_ms": elapsed,
            }
        }
        # An application without documents is not a gap in the documents.
        is_gap = message.outcome == Outcome.INSUFFICIENT_EVIDENCE and state["gap_reason"] != "no_documents"
        if is_gap and message.intent != Intent.RESEARCH:
            payloads[EventType.KNOWLEDGE_GAP] = {
                "message_id": str(message.id),
                "question": mask_identifiers(question),
                "reason": state["gap_reason"],
            }
        for event_type, payload in payloads.items():
            try:
                self._events.publish(Event(event_type=event_type, producer=PRODUCER, actor_id=user.id, payload=payload))
            except Exception:
                # The answer is saved. Losing it for the user because the bus is down would be worse.
                logger.exception("event not published", extra={"event_type": event_type})

    def on_decision(self, event: Event) -> None:
        """Tells the user in their conversation what the payer decided about a case that was started there."""
        payload = event.payload
        if payload.get("subject_type") not in CASE_LABELS or not payload.get("conversation_id"):
            return
        message_id = uuid.UUID(event.event_id)
        with self._sessions() as session:
            conversation = session.get(Conversation, uuid.UUID(payload["conversation_id"]))
            if conversation is None or conversation.user_id != payload["requested_by"]:
                return
            if session.get(Message, message_id):
                return  # A repeated event.
            label = CASE_LABELS[payload["subject_type"]]
            text = f"The payer has {payload['decision']} {label} {payload['number']}. {payload.get('comment') or ''}"
            message = Message(
                id=message_id,
                conversation_id=conversation.id,
                role="assistant",
                content=text.strip(),
                outcome=Outcome.UPDATE,
                created_at=utcnow(),
            )
            session.add(message)
            conversation.updated_at = message.created_at
            session.commit()
            conversation_id = conversation.id
        self._memory.forget(conversation_id)

    # Conversations and feedback

    def list_conversations(
        self, user: Principal, search: str | None = None, limit: int = 100, offset: int = 0
    ) -> list[ConversationOut]:
        query = (
            select(Conversation)
            .where(Conversation.user_id == user.id)
            .order_by(Conversation.updated_at.desc(), Conversation.id)
            .limit(limit)
            .offset(offset)
        )
        if search and search.strip():
            text = search.strip()
            found = select(Message.conversation_id).where(Message.content.icontains(text, autoescape=True))
            query = query.where(or_(Conversation.title.icontains(text, autoescape=True), Conversation.id.in_(found)))
        with self._sessions() as session:
            return [ConversationOut.model_validate(c) for c in session.scalars(query)]

    def get_conversation(self, conversation_id: uuid.UUID, user: Principal) -> ConversationDetail:
        with self._sessions() as session:
            conversation = self._own_conversation(session, conversation_id, user)
            query = select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at)
            return ConversationDetail(
                id=conversation.id,
                title=conversation.title,
                updated_at=conversation.updated_at,
                messages=[MessageOut.model_validate(m) for m in session.scalars(query)],
            )

    def save_feedback(self, message_id: uuid.UUID, body: FeedbackRequest, user: Principal) -> None:
        with self._sessions() as session:
            message = session.get(Message, message_id)
            if message is None or message.role != "assistant":
                raise ApiError(404, "message_not_found", "There is no such answer.")
            self._own_conversation(session, message.conversation_id, user)
            query = select(MessageFeedback).where(
                MessageFeedback.message_id == message_id, MessageFeedback.user_id == user.id
            )
            feedback = session.scalar(query) or MessageFeedback(message_id=message_id, user_id=user.id)
            feedback.rating = body.rating
            feedback.comment = body.comment
            session.add(feedback)
            session.commit()

    def feedback_summary(self, days: int) -> FeedbackSummary:
        query = (
            select(MessageFeedback.rating, func.count())
            .where(MessageFeedback.created_at >= utcnow() - timedelta(days=days))
            .group_by(MessageFeedback.rating)
        )
        with self._sessions() as session:
            counts = dict(session.execute(query).all())
        return FeedbackSummary(days=days, up=counts.get("up", 0), down=counts.get("down", 0))

    @staticmethod
    def _own_conversation(session: Session, conversation_id: uuid.UUID, user: Principal) -> Conversation:
        conversation = session.get(Conversation, conversation_id)
        if conversation is None or conversation.user_id != user.id:
            raise ApiError(404, "conversation_not_found", "There is no such conversation.")
        return conversation

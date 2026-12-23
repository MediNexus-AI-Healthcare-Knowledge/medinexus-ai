import json
import logging
from collections.abc import Iterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from medinexus_shared.logging import correlation_id_var, get_correlation_id
from medinexus_shared.schemas import ApiError
from medinexus_shared.security import ALL_USER_ROLES, Principal, Role, require_roles
from medinexus_shared.utilities.app import ERROR_RESPONSES

from .schemas import ChatRequest, ChatResponse, ConversationDetail, ConversationOut, FeedbackRequest, FeedbackSummary
from .service import ChatService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", responses=ERROR_RESPONSES)
signed_in_user = require_roles(*ALL_USER_ROLES)


def get_chat(request: Request) -> ChatService:
    return request.app.state.chat


@router.post("/chat", tags=["chat"], summary="Ask a question")
def chat(
    body: ChatRequest, user: Principal = Depends(signed_in_user), service: ChatService = Depends(get_chat)
) -> ChatResponse:
    *_, response = service.answer(body, service.prepare(body, user), user)
    return response


@router.post(
    "/chat/stream",
    tags=["chat"],
    summary="Ask a question and follow the agents",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "Events: step, answer, error"}},
)
def chat_stream(
    body: ChatRequest, user: Principal = Depends(signed_in_user), service: ChatService = Depends(get_chat)
) -> StreamingResponse:
    """Sends a `step` event as each agent finishes, then one `answer` event with the verified answer."""
    history = service.prepare(body, user)
    correlation_id = get_correlation_id()

    def events() -> Iterator[str]:
        # Each part of a streamed response can run in a different thread with its own context.
        correlation_id_var.set(correlation_id)
        items = service.answer(body, history, user)
        try:
            for item in items:
                name = "answer" if isinstance(item, ChatResponse) else "step"
                yield f"event: {name}\ndata: {item.model_dump_json()}\n\n"
                correlation_id_var.set(correlation_id)
        except ApiError as exc:
            yield _error(exc.code, exc.message, correlation_id)
        except Exception:
            logger.exception("streamed answer failed")
            yield _error("internal_error", "Something went wrong while answering. Try again.", correlation_id)

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return StreamingResponse(events(), media_type="text/event-stream", headers=headers)


def _error(code: str, message: str, correlation_id: str) -> str:
    body = {"code": code, "message": message, "correlation_id": correlation_id}
    return f"event: error\ndata: {json.dumps(body)}\n\n"


@router.get("/conversations", tags=["conversations"], summary="The user's conversations")
def conversations(
    search: Annotated[str | None, Query(max_length=100, description="Words in the title or in a message")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    user: Principal = Depends(signed_in_user),
    service: ChatService = Depends(get_chat),
) -> list[ConversationOut]:
    """Newest first."""
    return service.list_conversations(user, search, limit, offset)


@router.get("/conversations/{conversation_id}", tags=["conversations"], summary="One conversation with its messages")
def conversation(
    conversation_id: UUID, user: Principal = Depends(signed_in_user), service: ChatService = Depends(get_chat)
) -> ConversationDetail:
    return service.get_conversation(conversation_id, user)


@router.get("/messages/feedback-summary", tags=["chat"], summary="How many answers were rated helpful")
def feedback_summary(
    days: Annotated[int, Query(ge=1, le=90)] = 7,
    _: Principal = Depends(require_roles(Role.REVIEWER_ADMIN)),
    service: ChatService = Depends(get_chat),
) -> FeedbackSummary:
    """Counts only. Conversations stay private."""
    return service.feedback_summary(days)


@router.put("/messages/{message_id}/feedback", status_code=204, tags=["chat"], summary="Rate an answer")
def feedback(
    message_id: UUID,
    body: FeedbackRequest,
    user: Principal = Depends(signed_in_user),
    service: ChatService = Depends(get_chat),
) -> None:
    service.save_feedback(message_id, body, user)

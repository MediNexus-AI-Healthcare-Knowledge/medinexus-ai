import operator
from typing import Annotated, TypedDict

from opentelemetry.context import Context

from medinexus_shared.schemas import SearchHit

from ..schemas import Action, Citation, Intent, Outcome, TraceStep


class AgentState(TypedDict, total=False):
    """Everything the agents share. A node returns only the fields that it changes."""

    question: str
    history: list[dict]

    intent: Intent
    standalone_question: str
    passages: list[SearchHit]
    draft: str
    sources_disagree: bool
    attempts: int
    problems: list[str]

    # Set by the Claims and Authorization agents. The policy answer is added below it.
    case_answer: str
    actions: list[Action]

    outcome: Outcome
    gap_reason: str
    answer: str
    citations: list[Citation]
    notices: list[str]
    trace: Annotated[list[TraceStep], operator.add]


class AgentContext(TypedDict):
    """Passed beside the state, so the access token is never saved or traced."""

    user_token: str
    conversation_id: str
    # LangGraph can run a node in another thread, so the parent span is passed on by hand.
    trace_parent: Context

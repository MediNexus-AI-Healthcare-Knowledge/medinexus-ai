import operator
from typing import Annotated, TypedDict

from medinexus_shared.schemas import SearchHit

from ..schemas import Citation, Intent, Outcome, TraceStep


class AgentState(TypedDict, total=False):
    """Everything the agents share. A node returns only the fields that it changes."""

    question: str
    history: list[dict]

    intent: Intent
    standalone_question: str
    passages: list[SearchHit]
    draft: str
    attempts: int
    problems: list[str]

    outcome: Outcome
    gap_reason: str
    answer: str
    citations: list[Citation]
    notices: list[str]
    trace: Annotated[list[TraceStep], operator.add]


class AgentContext(TypedDict):
    """Passed beside the state, so the access token is never saved or traced."""

    user_token: str

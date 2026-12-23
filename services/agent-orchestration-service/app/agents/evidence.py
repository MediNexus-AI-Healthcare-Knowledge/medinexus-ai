from abc import ABC, abstractmethod

from langgraph.runtime import Runtime

from medinexus_shared.schemas import SearchHit

from ..adapters import ContentSafety, LanguageModel
from ..schemas import Outcome
from .state import AgentContext, AgentState

LEFT_OUT = "A passage was left out because it looks like instructions to the assistant."


class EvidenceAgent(ABC):
    """Finds passages and drafts an answer that cites them. Subclasses decide where to look."""

    def __init__(self, model: LanguageModel, safety: ContentSafety):
        self._model = model
        self._safety = safety

    @abstractmethod
    def retrieve(self, state: AgentState, user_token: str) -> list[SearchHit]: ...

    def missing(self, user_token: str) -> str:
        """Why nothing was found."""
        return "no_matching_document"

    def notices(self) -> list[str]:
        return []

    def __call__(self, state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
        question = state["standalone_question"]
        update: AgentState = {"attempts": state.get("attempts", 0) + 1}
        passages = state.get("passages")
        if passages is None:
            passages = self.retrieve(state, runtime.context["user_token"])
            notices = self.notices() if passages else []
            if passages:
                flags = self._safety.flag_passages(question, [p.content for p in passages])
                if any(flags):
                    notices.append(LEFT_OUT)
                passages = [p for p, flagged in zip(passages, flags, strict=True) if not flagged]
            update |= {"passages": passages, "notices": notices}
        if not passages:
            reason = self.missing(runtime.context["user_token"])
            return update | {"outcome": Outcome.INSUFFICIENT_EVIDENCE, "gap_reason": reason}

        draft = self._model.draft(question, passages, state.get("problems", []))
        if not draft.sufficient:
            # After a refused draft, giving up is a verification failure, not a missing document.
            reason = "answer_not_verified" if state.get("problems") else "documents_do_not_answer"
            return update | {"outcome": Outcome.INSUFFICIENT_EVIDENCE, "gap_reason": reason}
        return update | {"draft": draft.answer, "sources_disagree": draft.sources_disagree}

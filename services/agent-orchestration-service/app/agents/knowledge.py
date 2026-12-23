from langgraph.runtime import Runtime

from ..adapters import ContentSafety, KnowledgeClient, LanguageModel
from ..schemas import Outcome
from .state import AgentContext, AgentState


class KnowledgeAgent:
    """Finds passages in approved documents and drafts an answer that cites them."""

    def __init__(self, knowledge: KnowledgeClient, model: LanguageModel, safety: ContentSafety, top_k: int):
        self._knowledge = knowledge
        self._model = model
        self._safety = safety
        self._top_k = top_k

    def __call__(self, state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
        question = state["standalone_question"]
        update: AgentState = {"attempts": state.get("attempts", 0) + 1}
        passages = state.get("passages")
        if passages is None:
            passages = self._knowledge.search(question, self._top_k, runtime.context["user_token"])
            if passages:
                flags = self._safety.flag_passages(question, [p.content for p in passages])
                if any(flags):
                    update["notices"] = ["A passage was left out because it looks like instructions to the assistant."]
                passages = [p for p, flagged in zip(passages, flags, strict=True) if not flagged]
            update["passages"] = passages
        if not passages:
            return update | {"outcome": Outcome.INSUFFICIENT_EVIDENCE, "gap_reason": "no_matching_document"}

        draft = self._model.draft(question, passages, state.get("problems", []))
        if not draft.sufficient:
            # After a refused draft, giving up is a verification failure, not a missing document.
            reason = "answer_not_verified" if state.get("problems") else "documents_do_not_answer"
            return update | {"outcome": Outcome.INSUFFICIENT_EVIDENCE, "gap_reason": reason}
        return update | {"draft": draft.answer}

    @staticmethod
    def route(state: AgentState) -> str:
        return "finalize" if "outcome" in state else "verification"

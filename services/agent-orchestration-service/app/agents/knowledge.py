from medinexus_shared.schemas import SearchHit

from ..adapters import ContentSafety, KnowledgeClient, LanguageModel
from .evidence import EvidenceAgent
from .state import AgentState


class KnowledgeAgent(EvidenceAgent):
    """Answers from the organization's approved documents."""

    def __init__(self, knowledge: KnowledgeClient, model: LanguageModel, safety: ContentSafety, top_k: int):
        super().__init__(model, safety)
        self._knowledge = knowledge
        self._top_k = top_k

    def retrieve(self, state: AgentState, user_token: str) -> list[SearchHit]:
        return self._knowledge.search(state["standalone_question"], self._top_k, user_token)

from medinexus_shared.schemas import ApiError, SearchHit

from ..adapters import ContentSafety, DocumentClient, KnowledgeClient, LanguageModel
from .evidence import EvidenceAgent
from .state import AgentState


class KnowledgeAgent(EvidenceAgent):
    """Answers from the organization's approved documents."""

    def __init__(
        self,
        knowledge: KnowledgeClient,
        documents: DocumentClient,
        model: LanguageModel,
        safety: ContentSafety,
        top_k: int,
    ):
        super().__init__(model, safety)
        self._knowledge = knowledge
        self._documents = documents
        self._top_k = top_k

    def retrieve(self, state: AgentState, user_token: str) -> list[SearchHit]:
        return self._knowledge.search(state["standalone_question"], self._top_k, user_token)

    def missing(self, user_token: str) -> str:
        """Tells an application without documents from a question that the documents don't cover."""
        try:
            documents = self._documents.list(user_token)
        except ApiError:
            return "no_matching_document"
        in_use = any(version["is_current"] for document in documents for version in document["versions"])
        return "no_matching_document" if in_use else "no_documents"

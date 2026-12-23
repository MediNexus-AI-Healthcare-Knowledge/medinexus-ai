import re

from medinexus_shared.logging import mask_identifiers
from medinexus_shared.schemas import SearchHit

from ..adapters import ContentSafety, LanguageModel, PubMedClient
from ..text import REQUEST_WORDS, STOP_WORDS
from .evidence import EvidenceAgent
from .state import AgentState

NOT_POLICY = "This comes from published research abstracts. It is not your organization's approved policy."
MAX_WORDS = 6
# A capitalized word after one of these is probably a person's name.
PERSON = re.compile(r"\b((?i:patient|member|mr|mrs|ms|miss|dr|named|called)\b\.?)(?:\s+[A-Z][\w'-]+){1,3}")


class ResearchAgent(EvidenceAgent):
    """Answers from PubMed abstracts, and labels the answer as research."""

    def __init__(self, pubmed: PubMedClient, model: LanguageModel, safety: ContentSafety):
        super().__init__(model, safety)
        self._pubmed = pubmed

    def retrieve(self, state: AgentState, user_token: str) -> list[SearchHit]:
        words = search_words(state["standalone_question"])
        return self._pubmed.search(words) if words else []

    def notices(self) -> list[str]:
        return [NOT_POLICY]


def search_words(question: str) -> list[str]:
    """Reduces a question to topic words, because these words leave the organization.

    Numbers and identifiers are removed. Names are removed only where the wording shows that they are names.
    """
    text = re.sub(r"\[[a-z-]+\]", " ", mask_identifiers(question))
    text = PERSON.sub(r"\1", text)
    words = re.findall(r"\b[A-Za-z][A-Za-z-]{2,}\b", text)
    topic = [w.lower() for w in words if w.lower() not in STOP_WORDS | REQUEST_WORDS]
    return list(dict.fromkeys(topic))[:MAX_WORDS]

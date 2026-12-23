from langgraph.runtime import Runtime

from ..adapters import DocumentClient
from ..schemas import Outcome
from ..text import content_words
from .state import AgentContext, AgentState

MAX_LISTED = 5
_REQUEST_WORDS = content_words(
    "document documents file files find list show latest current version versions status processing upload uploaded "
    "cover covers covering exist available approved indexed ready"
)
_PROCESSING = {
    "uploaded": "waiting to be read",
    "extracting": "being read",
    "extracted": "being indexed",
    "indexed": "indexed",
}


class DocumentAgent:
    """Says which documents exist and what state they are in. Every fact comes from the Document Service."""

    def __init__(self, documents: DocumentClient):
        self._documents = documents

    def __call__(self, state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
        topic = content_words(state["standalone_question"]) - _REQUEST_WORDS
        documents = self._documents.list(runtime.context["user_token"])
        if topic:
            scored = [(len(topic & _words(d)) / len(topic), d) for d in documents]
            best = max((score for score, _ in scored), default=0)
            documents = [d for score, d in scored if score and score == best]
        if not documents:
            answer = "I couldn't find a document about that among the ones you can access."
            return {"outcome": Outcome.NOT_FOUND, "answer": answer}
        lines = [_describe(d) for d in documents[:MAX_LISTED]]
        heading = "I found this document:" if len(lines) == 1 else f"I found {len(documents)} documents:"
        if len(documents) > MAX_LISTED:
            heading = f"I found {len(documents)} documents. These are the newest {MAX_LISTED}:"
        ending = "Open the Documents page to download, upload or approve documents."
        return {"outcome": Outcome.COMPLETED, "answer": "\n".join([heading, *lines, ending])}


def _words(document: dict) -> set[str]:
    return content_words(f"{document['title']} {document['category'].replace('_', ' ')} {document['department']}")


def _describe(document: dict) -> str:
    states = []
    for version in reversed(document["versions"]):
        name = f"version {version['version_number']}"
        if version["is_current"]:
            text = f"{name} is in use since {version['effective_date']}"
            if version["review_date"]:
                text += f", review by {version['review_date']}"
            states.append(text)
        elif version["processing_status"] == "failed":
            states.append(f"{name} could not be read: {(version['processing_error'] or 'unknown reason').rstrip('.')}")
        elif version["approval_status"] != "approved":
            progress = _PROCESSING[version["processing_status"]]
            approval = "waiting for review" if version["approval_status"] == "pending" else version["approval_status"]
            states.append(f"{name} is {progress}, {approval}")
        else:
            states.append(f"{name} is approved but not in use")
    return f"• {document['title']} ({document['department']}): {'; '.join(states)}."

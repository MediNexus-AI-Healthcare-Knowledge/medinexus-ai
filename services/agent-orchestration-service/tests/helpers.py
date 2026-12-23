from datetime import date

from app.adapters.language_model import Classification, Draft
from app.schemas import Intent
from medinexus_shared.schemas import SearchHit


def hit(content, title="Sepsis SOP", document_id="d1", **changes) -> SearchHit:
    values = {
        "chunk_id": f"{document_id}-1",
        "document_id": document_id,
        "version_id": f"{document_id}-v1",
        "version_number": 1,
        "title": title,
        "category": "sop",
        "department": "Nursing",
        "section": None,
        "page_start": 1,
        "page_end": 1,
        "content": content,
        "effective_date": date(2026, 1, 1),
        "score": 0.03,
    }
    return SearchHit(**values | changes)


class FakeKnowledge:
    def __init__(self, hits=()):
        self.hits = list(hits)
        self.calls = []
        self.error = None

    def search(self, query, top_k, user_token):
        self.calls.append((query, user_token))
        if self.error:
            raise self.error
        return self.hits

    def close(self): ...


class ScriptedModel:
    """Returns prepared drafts, so that tests can control what the 'LLM' says."""

    name = "scripted"

    def __init__(self, *drafts, intent=Intent.KNOWLEDGE, standalone=None, refuse=()):
        self.drafts = list(drafts)
        self.intent = intent
        self.standalone = standalone
        self.refuse = list(refuse)
        self.histories = []
        self.problems = []

    def classify(self, question, history):
        self.histories.append(history)
        return Classification(self.intent, self.standalone or question)

    def draft(self, question, passages, problems):
        self.problems.append(problems)
        text = self.drafts.pop(0)
        return Draft(bool(text), text)

    def unsupported(self, statements, passages):
        return self.refuse.pop(0) if self.refuse else []

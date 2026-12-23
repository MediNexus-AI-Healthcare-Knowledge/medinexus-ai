from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.adapters import LocalSearchIndex, SearchFilter
from app.adapters.azure_index import filter_expression, index_definition, metadata_fields, to_chunk
from app.config import Settings
from app.main import create_app
from medinexus_shared.messaging import InMemoryEventBus
from medinexus_shared.schemas import DocumentContent, DocumentMetadata, Event, EventType, ExtractedPage
from medinexus_shared.security import Role
from medinexus_shared.testing import as_user, install_fake_auth

TODAY = datetime.now(UTC).date()
NURSE = as_user("nurse", Role.CLINICIAN)


class FakeDocuments:
    def __init__(self):
        self.contents: dict[str, DocumentContent] = {}
        self.reports = []

    def content(self, document_id, version_id):
        return self.contents[version_id]

    def report(self, document_id, version_id, status, chunks=None, error=None):
        self.reports.append((version_id, status, chunks))

    def close(self): ...


def metadata(version_id="v1", **changes) -> DocumentMetadata:
    values = {
        "document_id": "d1",
        "version_id": version_id,
        "version_number": 1,
        "title": "Hand Hygiene SOP",
        "category": "sop",
        "department": "Infection Control",
        "allowed_roles": ["clinician"],
        "effective_date": date(2026, 1, 1),
        "approval_status": "approved",
        "storage_ref": "ref",
    }
    return DocumentMetadata(**values | changes)


@pytest.fixture
def documents():
    return FakeDocuments()


@pytest.fixture
def events():
    return InMemoryEventBus()


@pytest.fixture
def client(documents, events):
    app = create_app(Settings(_env_file=None, local_index_path=":memory:", event_bus="memory"), events, documents)
    install_fake_auth(app)
    with TestClient(app) as client:
        yield client


def process(documents, events, text="Rub hands for 20 seconds.", reason="content", version_id="v1", **changes):
    pages = [ExtractedPage(page_number=1, text=text)]
    documents.contents[version_id] = DocumentContent(metadata=metadata(version_id, **changes), pages=pages)
    payload = {"document_id": "d1", "version_id": version_id, "reason": reason}
    events.publish(Event(event_type=EventType.DOCUMENT_PROCESSED, producer="test", payload=payload))


def search(client, query="How long should I rub my hands?", headers=NURSE, **body):
    response = client.post("/api/v1/search", json={"query": query, **body}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["hits"]


def test_processed_document_can_be_found(client, documents, events):
    process(documents, events)
    hits = search(client)
    assert hits[0]["content"] == "Rub hands for 20 seconds."
    assert documents.reports == [("v1", "indexed", 1)]


@pytest.mark.parametrize(
    "changes",
    [
        {"approval_status": "draft"},
        {"approval_status": "pending"},
        {"approval_status": "rejected"},
        {"effective_date": TODAY + timedelta(days=1)},
        {"expiry_date": TODAY},
        {"superseded_on": TODAY},
        {"allowed_roles": ["claims_staff"]},
    ],
)
def test_documents_the_user_must_not_see(client, documents, events, changes):
    process(documents, events, **changes)
    assert search(client) == []


def test_metadata_event_changes_access_without_new_embeddings(client, documents, events):
    process(documents, events, approval_status="draft")
    process(documents, events, reason="metadata")
    assert len(search(client)) == 1
    process(documents, events, reason="metadata", superseded_on=TODAY)
    assert search(client) == []
    assert len(documents.reports) == 1


def test_metadata_event_for_a_missing_version_indexes_it(client, documents, events):
    process(documents, events, reason="metadata")
    assert len(search(client)) == 1


def test_repeated_event_does_not_duplicate(client, documents, events):
    process(documents, events)
    process(documents, events)
    assert len(search(client)) == 1


def test_roles_in_the_body_are_ignored(client, documents, events):
    process(documents, events, allowed_roles=["claims_staff"])
    assert search(client, roles=["claims_staff"]) == []


def test_services_cannot_search_as_users(client):
    response = client.post("/api/v1/search", json={"query": "hands"}, headers=as_user("service", Role.SERVICE))
    assert response.status_code == 403


def test_filters_and_overdue_review(client, documents, events):
    process(documents, events, review_date=TODAY - timedelta(days=1))
    process(documents, events, version_id="v2", category="medical_policy", text="Rub hands with care.")
    hits = search(client, categories=["sop"])
    assert [(h["version_id"], h["review_overdue"]) for h in hits] == [("v1", True)]


@pytest.mark.parametrize("query", ['"unbalanced', "a AND OR NOT (", "*", "title:hands", "'; drop table chunks; --"])
def test_query_syntax_is_not_interpreted(client, documents, events, query):
    process(documents, events)
    search(client, query=query + " hands")
    assert len(search(client)) == 1


def test_index_refuses_vectors_from_another_model(tmp_path):
    path = str(tmp_path / "index.db")
    LocalSearchIndex(path, "hashing", 512)
    with pytest.raises(RuntimeError, match="reprocess"):
        LocalSearchIndex(path, "azure", 1024)


# The Azure adapter's request building. These do not contact Azure.


def test_azure_filter():
    where = SearchFilter(roles=(Role.CLINICIAN,), on=date(2026, 5, 1), departments=("O'Neil, Ward",))
    assert filter_expression(where) == (
        "approval_status eq 'approved' and effective_date le 2026-05-01T00:00:00Z"
        " and valid_until gt 2026-05-01T00:00:00Z"
        " and allowed_roles/any(r: search.in(r, 'clinician', '|'))"
        " and search.in(department, 'O''Neil, Ward', '|')"
    )


def test_azure_fields_match_the_index_definition():
    names = {field.name for field in index_definition("test", 8).fields}
    assert set(metadata_fields(metadata())) <= names


def test_azure_result_round_trip():
    result = {
        "chunk_id": "c1",
        "content": "text",
        "section": None,
        "page_start": 1,
        "page_end": 1,
        "@search.score": 0.5,
        **metadata_fields(metadata()),
    }
    assert to_chunk(result).metadata == metadata()

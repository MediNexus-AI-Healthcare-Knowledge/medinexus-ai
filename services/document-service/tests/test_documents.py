import io
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app.adapters.extraction import ExtractionError, LocalExtractor
from app.config import Settings
from app.main import create_app
from app.models import Base
from medinexus_shared.messaging import InMemoryEventBus
from medinexus_shared.schemas import Event, EventType
from medinexus_shared.security import Role
from medinexus_shared.testing import as_user, install_fake_auth

URL = "/api/v1/documents"
MANAGER = as_user("manager", Role.KNOWLEDGE_MANAGER)
NURSE = as_user("nurse", Role.CLINICIAN)
SERVICE = as_user("knowledge-service", Role.SERVICE)
FIELDS = {
    "title": "Hand Hygiene",
    "category": "sop",
    "department": "Infection Control",
    "allowed_roles": ["clinician"],
    "effective_date": "2026-01-01",
}


@pytest.fixture
def events():
    return InMemoryEventBus()


@pytest.fixture
def client(tmp_path, events):
    app = create_app(Settings(_env_file=None, storage_folder=str(tmp_path), event_bus="memory"), events)
    install_fake_auth(app)
    Base.metadata.create_all(app.state.session_factory.kw["bind"])
    with TestClient(app) as client:
        yield client


def upload(client, text="Clean hands often.", name="file.md", url=URL, headers=MANAGER, **fields):
    data = text if isinstance(text, bytes) else text.encode()
    body = (FIELDS if url == URL else {"effective_date": "2026-01-01"}) | fields
    return client.post(url, data=body, files={"file": (name, data)}, headers=headers)


def decide(events, version_id, decision="approved", by="reviewer"):
    payload = {
        "approval_id": f"approval-{version_id}",
        "subject_type": "document_version",
        "subject_id": version_id,
        "decision": decision,
        "decided_by": by,
        "comment": None,
    }
    events.publish(Event(event_type=EventType.APPROVAL_DECIDED, producer="test", payload=payload))


def test_upload_is_extracted_and_announced(client, events):
    document = upload(client).json()
    version = client.get(f"{URL}/{document['id']}", headers=MANAGER).json()["versions"][0]
    assert version["processing_status"] == "extracted"
    assert version["approval_status"] == "draft"
    assert [e.event_type for e in events.published] == ["document.uploaded", "document.processed"]
    content = client.get(f"{URL}/{document['id']}/versions/{version['id']}/content", headers=SERVICE).json()
    assert content["pages"] == [{"page_number": 1, "text": "Clean hands often."}]


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"name": "virus.exe"}, 415),
        ({"name": "fake.pdf"}, 422),
        ({"text": b""}, 422),
        ({"text": b"\xff\xfe\x00"}, 422),
        ({"text": b"x" * (20 * 1024 * 1024 + 1)}, 413),
        ({"expiry_date": "2025-01-01"}, 422),
        ({"allowed_roles": ["service"]}, 422),
        ({"allowed_roles": ["everyone"]}, 422),
        ({"title": "  "}, 422),
        ({"headers": NURSE}, 403),
        ({"headers": {}}, 401),
    ],
)
def test_bad_uploads_are_refused(client, events, changes, status):
    assert upload(client, **changes).status_code == status
    assert events.published == []


def test_file_name_cannot_leave_the_folder(client):
    version = upload(client, name="../../etc/passwd.md").json()["versions"][0]
    assert version["file_name"] == "passwd.md"


def test_same_file_twice_is_refused(client):
    upload(client)
    assert upload(client, title="Another title").status_code == 409


def test_unreadable_pdf_fails_with_a_reason(client):
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    data = io.BytesIO()
    writer.write(data)
    document = upload(client, data.getvalue(), "scan.pdf").json()
    version = client.get(f"{URL}/{document['id']}", headers=MANAGER).json()["versions"][0]
    assert version["processing_status"] == "failed"
    assert "scan" in version["processing_error"]


def test_damaged_pdf():
    with pytest.raises(ExtractionError):
        LocalExtractor().extract(b"%PDF-1.7 nonsense", "application/pdf")


def test_drafts_and_restricted_documents_are_hidden(client, events):
    document = upload(client).json()
    version_id = document["versions"][0]["id"]
    file_url = f"{URL}/{document['id']}/versions/{version_id}/file"
    assert client.get(URL, headers=NURSE).json()["total"] == 0
    assert client.get(file_url, headers=NURSE).status_code == 404

    decide(events, version_id)
    assert client.get(URL, headers=NURSE).json()["total"] == 1
    assert client.get(file_url, headers=NURSE).content == b"Clean hands often."

    researcher = as_user("researcher", Role.RESEARCHER)
    assert client.get(URL, headers=researcher).json()["total"] == 0
    assert client.get(f"{URL}/{document['id']}", headers=researcher).status_code == 404


def test_content_is_for_services_only(client):
    document = upload(client).json()
    url = f"{URL}/{document['id']}/versions/{document['versions'][0]['id']}/content"
    assert client.get(url, headers=MANAGER).status_code == 403


def test_uploader_cannot_approve_their_own_version(client, events):
    document = upload(client).json()
    decide(events, document["versions"][0]["id"], by="manager")
    version = client.get(f"{URL}/{document['id']}", headers=MANAGER).json()["versions"][0]
    assert version["approval_status"] == "draft"
    assert "Ask someone else" in version["approval_note"]


def test_late_request_does_not_undo_a_decision(client, events):
    version_id = upload(client).json()["versions"][0]["id"]
    decide(events, version_id, "rejected")
    payload = {"approval_id": f"approval-{version_id}", "subject_type": "document_version", "subject_id": version_id}
    events.publish(Event(event_type=EventType.APPROVAL_REQUESTED, producer="test", payload=payload))
    assert client.get(URL, headers=MANAGER).json()["items"][0]["versions"][0]["approval_status"] == "rejected"


@pytest.mark.parametrize("approve_newest_first", [False, True])
@pytest.mark.parametrize(("starts_in", "current"), [(0, [2]), (30, [1])])
def test_new_version_takes_over_on_its_effective_date(client, events, approve_newest_first, starts_in, current):
    document = upload(client).json()
    starts = (date.today() + timedelta(days=starts_in)).isoformat()
    updated = upload(client, "Version two.", url=f"{URL}/{document['id']}/versions", effective_date=starts).json()
    ids = [v["id"] for v in updated["versions"]]
    for version_id in reversed(ids) if approve_newest_first else ids:
        decide(events, version_id)
    versions = client.get(f"{URL}/{document['id']}", headers=MANAGER).json()["versions"]
    assert [v["version_number"] for v in versions if v["is_current"]] == current
    assert versions[0]["superseded_on"] == starts


def test_old_version_leaves_the_index_before_the_new_one_enters(client, events):
    document = upload(client).json()
    updated = upload(client, "Version two.", url=f"{URL}/{document['id']}/versions").json()
    old, new = (v["id"] for v in updated["versions"])
    decide(events, old)
    count = len(events.published)
    decide(events, new)
    assert [e.payload["version_id"] for e in events.published[count + 1 :]] == [old, new]


def test_repeated_upload_event_does_not_restart_finished_work(client, events):
    document = upload(client).json()
    version_id = document["versions"][0]["id"]
    url = f"{URL}/{document['id']}/versions/{version_id}/processing-status"
    assert client.put(url, json={"status": "indexed", "chunk_count": 3}, headers=SERVICE).status_code == 204
    assert client.put(url, json={"status": "indexed"}, headers=MANAGER).status_code == 403
    count = len(events.published)
    events.publish(events.published[0])
    assert len(events.published) == count + 1

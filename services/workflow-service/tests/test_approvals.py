import uuid

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import Base
from medinexus_shared.messaging import InMemoryEventBus
from medinexus_shared.security import Role
from medinexus_shared.testing import as_user, install_fake_auth

URL = "/api/v1/approvals"
MANAGER = as_user("manager", Role.KNOWLEDGE_MANAGER)
REVIEWER = as_user("reviewer", Role.REVIEWER_ADMIN)
SUBJECT = str(uuid.uuid4())


@pytest.fixture
def events():
    return InMemoryEventBus()


@pytest.fixture
def client(events):
    app = create_app(Settings(_env_file=None, event_bus="memory"), events)
    install_fake_auth(app)
    Base.metadata.create_all(app.state.session_factory.kw["bind"])
    with TestClient(app) as client:
        yield client


def ask(client, headers=MANAGER):
    body = {"subject_type": "document_version", "subject_id": SUBJECT, "title": "Hand Hygiene"}
    return client.post(URL, json=body, headers=headers)


def decide(client, approval_id, headers=REVIEWER, decision="approved"):
    return client.post(f"{URL}/{approval_id}/decision", json={"decision": decision}, headers=headers)


def test_request_then_decision(client, events):
    approval = ask(client).json()
    assert client.get(URL, params={"status": "pending"}, headers=REVIEWER).json()[0]["id"] == approval["id"]
    assert decide(client, approval["id"]).json()["status"] == "approved"
    assert [e.event_type for e in events.published] == ["approval.requested", "approval.decided"]
    assert events.published[1].payload["decided_by"] == "reviewer"
    assert events.published[1].payload["subject_id"] == SUBJECT


def test_decision_is_final(client, events):
    approval = ask(client).json()
    decide(client, approval["id"])
    assert decide(client, approval["id"], decision="rejected").status_code == 409
    assert len(events.published) == 2


def test_nobody_decides_their_own_request(client):
    approval = ask(client, REVIEWER).json()
    assert decide(client, approval["id"]).status_code == 403


def test_only_one_open_request_per_subject(client):
    approval = ask(client).json()
    assert ask(client).status_code == 409
    decide(client, approval["id"], decision="rejected")
    assert ask(client).status_code == 201


def test_roles(client):
    nurse = as_user("nurse", Role.CLINICIAN)
    approval = ask(client).json()
    assert ask(client, nurse).status_code == 403
    assert decide(client, approval["id"], MANAGER).status_code == 403
    assert decide(client, uuid.uuid4()).status_code == 404

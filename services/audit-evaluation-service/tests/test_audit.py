import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import Base
from medinexus_shared.messaging import InMemoryEventBus
from medinexus_shared.schemas import Event, EventType
from medinexus_shared.security import Role
from medinexus_shared.testing import as_user, install_fake_auth

ADMIN = as_user("admin", Role.REVIEWER_ADMIN)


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


def test_every_event_type_is_recorded_once(client, events):
    payload = {"question": "What is the visitor policy?", "reason": "no_matching_document"}
    for event_type in EventType:
        event = Event(event_type=event_type, producer="test", actor_id="u1", correlation_id="c-1", payload=payload)
        events.publish(event)
        events.publish(event)
    assert len(client.get("/api/v1/audit-events", headers=ADMIN).json()) == len(EventType)
    gaps = client.get("/api/v1/knowledge-gaps", headers=ADMIN).json()
    assert [g["question"] for g in gaps] == ["What is the visitor policy?"]


def test_filters(client, events):
    for actor in ("u1", "u2"):
        events.publish(Event(event_type=EventType.CHAT_COMPLETED, producer="test", actor_id=actor))
    found = client.get("/api/v1/audit-events", params={"actor_id": "u1"}, headers=ADMIN).json()
    assert [e["actor_id"] for e in found] == ["u1"]


def test_roles(client):
    manager = as_user("m", Role.KNOWLEDGE_MANAGER)
    assert client.get("/api/v1/audit-events", headers=manager).status_code == 403
    assert client.get("/api/v1/knowledge-gaps", headers=manager).status_code == 200
    assert client.get("/api/v1/knowledge-gaps", headers=as_user("n", Role.CLINICIAN)).status_code == 403

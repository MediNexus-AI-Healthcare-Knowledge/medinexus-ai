from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import Base
from medinexus_shared.messaging import InMemoryEventBus
from medinexus_shared.schemas import Event, EventType
from medinexus_shared.security import Role
from medinexus_shared.testing import as_user, install_fake_auth
from medinexus_shared.utilities.database import utcnow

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


def test_summary(client, events):
    for outcome, latency in (("answered", 100), ("answered", 300), ("insufficient_evidence", 200)):
        payload = {"outcome": outcome, "intent": "knowledge", "latency_ms": latency}
        events.publish(Event(event_type=EventType.CHAT_COMPLETED, producer="test", payload=payload))
    old = utcnow() - timedelta(days=10)
    events.publish(Event(event_type=EventType.CHAT_COMPLETED, producer="test", occurred_at=old, payload={}))

    week = client.get("/api/v1/audit-events/summary", headers=ADMIN).json()
    assert (week["answers"], week["median_latency_ms"]) == (3, 200)
    assert week["by_outcome"] == {"answered": 2, "insufficient_evidence": 1}
    assert [day["count"] for day in week["per_day"]] == [0] * 6 + [3]
    month = client.get("/api/v1/audit-events/summary", params={"days": 30}, headers=ADMIN).json()
    assert (month["answers"], month["by_intent"]["none"]) == (4, 1)
    assert client.get("/api/v1/audit-events/summary", headers=as_user("m", Role.KNOWLEDGE_MANAGER)).status_code == 403


def test_summary_without_any_activity(client):
    summary = client.get("/api/v1/audit-events/summary", headers=ADMIN).json()
    assert (summary["answers"], summary["median_latency_ms"], summary["open_knowledge_gaps"]) == (0, None, 0)


def test_gap_can_be_resolved(client, events):
    payload = {"question": "What is the visitor policy?", "reason": "no_matching_document"}
    events.publish(Event(event_type=EventType.KNOWLEDGE_GAP, producer="test", payload=payload))
    [gap] = client.get("/api/v1/knowledge-gaps", params={"status": "open"}, headers=ADMIN).json()
    url = f"/api/v1/knowledge-gaps/{gap['id']}"
    nurse = as_user("n", Role.CLINICIAN)
    assert client.patch(url, json={"status": "resolved"}, headers=nurse).status_code == 403
    assert client.patch(url, json={"status": "resolved"}, headers=ADMIN).json()["status"] == "resolved"
    assert client.get("/api/v1/knowledge-gaps", params={"status": "open"}, headers=ADMIN).json() == []

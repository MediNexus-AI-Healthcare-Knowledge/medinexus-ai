import uuid
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import update

from app.config import Settings
from app.main import create_app
from app.mock_payer import create_app as create_payer
from app.models import Base, Claim
from app.payer import PayerClient
from medinexus_shared.messaging import InMemoryEventBus
from medinexus_shared.security import Role
from medinexus_shared.testing import as_user, install_fake_auth

BILLER = as_user("biller", Role.CLAIMS_STAFF)
COORDINATOR = as_user("coordinator", Role.AUTH_COORDINATOR)
KEY = SecretStr("payer-key")
CLAIM = {
    "member_reference": "TEST-1234",
    "service_code": "72148",
    "description": "Lumbar spine MRI",
    "amount": "800.00",
    "date_of_service": (date.today() - timedelta(days=5)).isoformat(),
}
AUTHORIZATION = {
    "member_reference": "TEST-1234",
    "service_code": "72148",
    "description": "Lumbar spine MRI",
    "supporting_information": "Back pain after six weeks of conservative treatment.",
}


class Payer:
    """Passes calls to the real mock payer application, and can be switched off."""

    def __init__(self):
        self.app = TestClient(create_payer(Settings(_env_file=None, payer_api_key=KEY)))
        self.down = False
        self.keys = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.keys.append(request.headers.get("Idempotency-Key"))
        if self.down:
            raise httpx.ConnectError("down")
        reply = self.app.request(
            request.method, request.url.path, content=request.content, headers=dict(request.headers)
        )
        return httpx.Response(reply.status_code, content=reply.content)


@pytest.fixture
def payer():
    return Payer()


@pytest.fixture
def events():
    return InMemoryEventBus()


@pytest.fixture
def client(events, payer):
    transport = httpx.MockTransport(payer)
    app = create_app(Settings(_env_file=None, event_bus="memory"), events, PayerClient("http://payer", KEY, transport))
    install_fake_auth(app)
    Base.metadata.create_all(app.state.session_factory.kw["bind"])
    with TestClient(app) as client:
        yield client


def start(client, path="claims", **changes):
    body, user = (CLAIM, BILLER) if path == "claims" else (AUTHORIZATION, COORDINATOR)
    response = client.post(f"/api/v1/{path}", json=body | changes, headers=user)
    assert response.status_code == 201, response.text
    return f"/api/v1/{path}/{response.json()['id']}", user


def submit(client, url, user):
    response = client.post(f"{url}/submit", headers=user)
    assert response.status_code == 200, response.text
    return response.json()


def test_nothing_is_sent_until_a_person_submits(client, events, payer):
    url, user = start(client)
    assert client.get(url, headers=user).json()["status"] == "draft"
    assert payer.keys == []
    assert events.published == []


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({}, "approved"),
        ({"date_of_service": "2025-01-01"}, "denied"),
        ({"amount": "2000"}, "needs_information"),
        ({"amount": "2000", "authorization_number": "PA-1"}, "approved"),
        ({"amount": "9000", "authorization_number": "PA-1"}, "pending"),
    ],
)
def test_claim_outcomes(client, changes, status):
    case = submit(client, *start(client, **changes))
    assert case["status"] == status
    assert case["status_reason"]
    assert [h["status"] for h in case["history"]] == ["draft", status]


def test_pending_authorization_is_decided_later_and_announced_once(client, events):
    conversation = str(uuid.uuid4())
    url, user = start(client, "authorizations", conversation_id=conversation)
    assert submit(client, url, user)["status"] == "pending"
    for _ in range(2):
        assert client.post(f"{url}/refresh", headers=user).json()["status"] == "approved"
    assert [e.event_type for e in events.published] == ["approval.requested", "approval.decided"]
    payload = events.published[1].payload
    assert (payload["decision"], payload["decided_by"]) == ("approved", "payer")
    assert (payload["conversation_id"], payload["requested_by"]) == (conversation, "coordinator")


def test_missing_information_can_be_added(client, payer):
    url, user = start(client, "authorizations", supporting_information="")
    assert submit(client, url, user)["status"] == "needs_information"
    body = {"supporting_information": AUTHORIZATION["supporting_information"]}
    assert client.patch(url, json=body, headers=user).status_code == 200
    assert submit(client, url, user)["status"] == "pending"
    assert payer.keys[0] != payer.keys[1]
    assert client.patch(url, json=body, headers=user).status_code == 409


def test_second_submission_is_refused(client, payer):
    url, user = start(client)
    submit(client, url, user)
    assert client.post(f"{url}/submit", headers=user).status_code == 409
    assert len(payer.keys) == 1


def test_payer_outage_changes_nothing_and_a_retry_uses_the_same_key(client, events, payer):
    url, user = start(client)
    payer.down = True
    assert client.post(f"{url}/submit", headers=user).status_code == 503
    assert client.get(url, headers=user).json()["status"] == "draft"
    assert events.published == []
    payer.down = False
    assert submit(client, url, user)["status"] == "approved"
    assert payer.keys[0] == payer.keys[1]


def test_submission_interrupted_by_a_crash_can_be_repeated(client):
    url, user = start(client)
    with client.app.state.session_factory() as session:
        session.execute(update(Claim).values(status="submitting"))
        session.commit()
    assert client.post(f"{url}/submit", headers=user).status_code == 409
    with client.app.state.session_factory() as session:
        session.execute(update(Claim).values(updated_at=datetime(2026, 1, 1, tzinfo=UTC)))
        session.commit()
    assert submit(client, url, user)["status"] == "approved"


@pytest.mark.parametrize(
    "changes",
    [
        {"member_reference": "123-45-6789"},
        {"member_reference": "W123456789"},
        {"amount": "-1"},
        {"date_of_service": (date.today() + timedelta(days=2)).isoformat()},
        {"service_code": "MRI"},
    ],
)
def test_bad_claims_are_refused(client, changes):
    assert client.post("/api/v1/claims", json=CLAIM | changes, headers=BILLER).status_code == 422


def test_each_role_sees_its_own_kind_of_case(client):
    url, _ = start(client)
    for user in (COORDINATOR, as_user("nurse", Role.CLINICIAN), as_user("manager", Role.KNOWLEDGE_MANAGER)):
        assert client.get(url, headers=user).status_code == 403
        assert client.post(f"{url}/submit", headers=user).status_code == 403
    assert client.get("/api/v1/authorizations", headers=BILLER).status_code == 403


def test_find_by_number_and_status(client):
    url, user = start(client)
    start(client)
    number = client.get(url, headers=user).json()["number"]
    found = client.get("/api/v1/claims", params={"number": number.lower()}, headers=user).json()
    assert [case["number"] for case in found] == [number]
    assert len(client.get("/api/v1/claims", params={"status": "draft"}, headers=user).json()) == 2


def test_mock_payer_checks_its_key(payer):
    assert payer.app.get("/payer/v1/requests/APP-1", headers={"X-API-Key": "wrong"}).status_code == 401


def test_summary_counts_each_status(client):
    start(client)
    url, user = start(client)
    submit(client, url, user)
    counts = client.get("/api/v1/claims/summary", headers=user).json()
    assert (counts["draft"], counts["approved"], counts["denied"]) == (1, 1, 0)
    assert client.get("/api/v1/claims/summary", headers=COORDINATOR).status_code == 403

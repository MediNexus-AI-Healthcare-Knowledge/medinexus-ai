"""The main paths through the running application, through the gateway.

Start the application first, then run: pytest tests/e2e
Each run uploads documents with a unique code word, so it can run again without a clean database.
"""

import json
import os
import time
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8080")
EVERYONE = ["clinician", "claims_staff", "knowledge_manager", "reviewer_admin"]


class User:
    def __init__(self, username):
        self.http = httpx.Client(base_url=f"{BASE_URL}/api/v1", timeout=30)
        token = self.call("POST", "/auth/dev-login", json={"username": username})["access_token"]
        self.http.headers["Authorization"] = f"Bearer {token}"

    def call(self, method, path, status=None, **kwargs):
        response = self.http.request(method, path, **kwargs)
        assert response.status_code == status if status else response.is_success, response.text
        return response.json() if response.content else None

    def ask(self, question):
        while True:
            response = self.http.post("/chat", json={"question": question})
            if response.status_code != 429:
                assert response.is_success, response.text
                return response.json()
            time.sleep(60 - time.time() % 60)  # The limit is counted per minute.


@pytest.fixture(scope="module")
def manager():
    return User("knowledge")


@pytest.fixture(scope="module")
def reviewer():
    return User("reviewer")


@pytest.fixture(scope="module")
def nurse():
    return User("nurse")


@pytest.fixture
def word():
    """A made-up ward name that no other document contains."""
    return "Ward" + "".join(chr(ord("a") + int(c, 16)) for c in uuid.uuid4().hex[:12])


def wait_for(check, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if result := check():
            return result
        time.sleep(0.3)
    raise AssertionError("timed out")


def upload(manager, text, path="/documents", title="E2E visiting hours", roles=EVERYONE, effective="2026-01-01"):
    fields = {"effective_date": effective}
    if path == "/documents":
        fields |= {"title": title, "category": "sop", "department": "E2E", "allowed_roles": roles}
    document = manager.call("POST", path, status=202, data=fields, files={"file": ("e2e.md", text.encode())})
    version = document["versions"][-1]
    wait_for(lambda: state(manager, document, version)["processing_status"] == "indexed")
    return document, version


def state(user, document, version):
    versions = user.call("GET", f"/documents/{document['id']}")["versions"]
    return next(v for v in versions if v["id"] == version["id"])


def request_approval(user, version):
    body = {"subject_type": "document_version", "subject_id": version["id"], "title": "E2E"}
    return user.call("POST", "/approvals", status=201, json=body)


def approve(manager, reviewer, document, version):
    approval = request_approval(manager, version)
    reviewer.call("POST", f"/approvals/{approval['id']}/decision", json={"decision": "approved"})
    wait_for(lambda: state(manager, document, version)["approval_status"] == "approved")


def wait_for_answer(user, question, expected):
    """The index catches up a moment after an approval."""

    def check():
        message = user.ask(question)["message"]
        return message if expected in message["content"] else None

    return wait_for(check, 10)


def test_upload_approve_ask_and_cite(manager, reviewer, nurse, word):
    question = f"How long are visits in {word}?"
    document, version = upload(manager, f"# Visiting hours\nVisits in {word} last at most 45 minutes.")

    # A draft must not be used, even though it is indexed.
    assert nurse.ask(question)["message"]["outcome"] == "insufficient_evidence"
    nurse.call("GET", f"/documents/{document['id']}", status=404)

    approve(manager, reviewer, document, version)
    message = wait_for_answer(nurse, question, "45 minutes")
    citation = message["citations"][0]
    assert (citation["document_id"], citation["section"]) == (document["id"], "Visiting hours")
    assert "verification" in [step["agent"] for step in message["trace"]]

    # A new version replaces the old one in answers.
    path = f"/documents/{document['id']}/versions"
    _, second = upload(manager, f"# Visiting hours\nVisits in {word} last at most 25 minutes.", path)
    approve(manager, reviewer, document, second)
    message = wait_for_answer(nurse, question, "25 minutes")
    assert "45" not in message["content"]


def test_restricted_document_is_never_shown_to_other_roles(manager, reviewer, nurse, word):
    text = f"Write-offs in {word} above 700 dollars need approval."
    document, version = upload(manager, text, roles=["claims_staff"])
    approve(manager, reviewer, document, version)
    question = f"Which write-offs in {word} need approval?"
    wait_for_answer(User("claims"), question, "700 dollars")
    message = nurse.ask(question)["message"]
    assert message["outcome"] == "insufficient_evidence"
    assert "700" not in json.dumps(message)
    hits = nurse.call("POST", "/search", json={"query": word})["hits"]
    assert document["id"] not in [hit["document_id"] for hit in hits]


def test_stream_ends_with_the_answer():
    with User("researcher").http.stream(
        "POST", "/chat/stream", json={"question": "What is the parking fee?"}
    ) as response:
        names = [line.removeprefix("event: ") for line in response.iter_lines() if line.startswith("event: ")]
    assert names[-1] == "answer"
    assert set(names[:-1]) == {"step"}


def test_audit_trail_links_the_request_to_its_events(reviewer, word):
    correlation_id = f"e2e-{uuid.uuid4().hex}"
    headers = {"X-Correlation-ID": correlation_id}
    User("authorization").call("POST", "/chat", json={"question": f"What is the {word} policy?"}, headers=headers)

    def events():
        found = reviewer.call("GET", "/audit-events", params={"correlation_id": correlation_id})
        return found if len(found) == 2 else None

    assert {e["event_type"] for e in wait_for(events)} == {"chat.completed", "knowledge.gap"}
    assert word in reviewer.call("GET", "/knowledge-gaps")[0]["question"]


def test_reviewer_cannot_approve_an_own_upload(manager, reviewer, word):
    document, version = upload(reviewer, f"Rules of {word}.")
    approval = request_approval(manager, version)
    reviewer.call("POST", f"/approvals/{approval['id']}/decision", json={"decision": "approved"})
    wait_for(lambda: state(manager, document, version)["approval_note"])
    assert state(manager, document, version)["approval_status"] == "draft"


def case_answer(user, question):
    answer = user.ask(question)
    message = answer["message"]
    assert message["outcome"] == "completed", message
    return answer["conversation_id"], message["actions"][0]["case_id"], message


def test_claim_from_chat_to_payer_decision():
    claims = User("claims")
    date = (datetime.now(UTC) - timedelta(days=10)).date()
    question = f"Start a claim for member TEST-1234, code 72148, for a lumbar spine MRI on {date}, $800"
    _, case_id, message = case_answer(claims, question)
    assert "Nothing has been sent" in message["content"]
    assert claims.call("GET", f"/claims/{case_id}")["status"] == "draft"
    User("nurse").call("GET", f"/claims/{case_id}", status=403)
    case = claims.call("POST", f"/claims/{case_id}/submit")
    assert case["status"] == "approved"
    assert "approved by the payer" in claims.ask(f"What is the status of {case['number']}?")["message"]["content"]


def test_authorization_decision_is_reported_in_the_conversation():
    coordinator = User("authorization")
    question = (
        "Start a prior authorization for member TEST-1234, code 72148, for a lumbar spine MRI, "
        "because back pain continues after six weeks of conservative treatment"
    )
    conversation, case_id, _ = case_answer(coordinator, question)
    assert coordinator.call("POST", f"/authorizations/{case_id}/submit")["status"] == "pending"
    case = coordinator.call("POST", f"/authorizations/{case_id}/refresh")
    assert case["status"] == "approved"

    def update():
        last = coordinator.call("GET", f"/conversations/{conversation}")["messages"][-1]
        return last if last["outcome"] == "update" else None

    assert case["number"] in wait_for(update)["content"]


def test_nurse_cannot_start_a_claim(nurse):
    message = nurse.ask("Start a claim for member TEST-1234, code 72148, for an MRI on 2026-12-01, $800")["message"]
    assert message["outcome"] == "not_permitted"


def test_document_agent_hides_drafts(manager, nurse, word):
    upload(manager, f"Text about {word}.", title=f"Rules of {word}")
    question = f"Which documents cover {word}?"
    assert word in manager.ask(question)["message"]["content"]
    assert nurse.ask(question)["message"]["outcome"] == "not_found"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/auth/service-token"),
        ("GET", f"/documents/{uuid.uuid4()}/versions/{uuid.uuid4()}/content"),
        ("PUT", f"/documents/{uuid.uuid4()}/versions/{uuid.uuid4()}/processing-status"),
    ],
)
def test_internal_endpoints_are_closed_at_the_gateway(reviewer, method, path):
    response = reviewer.http.request(method, path, json={})
    assert response.status_code == 404
    assert "correlation_id" not in response.text  # The gateway answered, not a service.


@pytest.mark.parametrize(
    "path", ["/documents", "/conversations", "/approvals", "/claims", "/authorizations", "/audit-events", "/users/me"]
)
def test_everything_needs_sign_in(path):
    response = httpx.get(f"{BASE_URL}/api/v1{path}")
    assert response.status_code == 401
    forged = {"Authorization": "Bearer eyJhbGciOiJub25lIn0.eyJzdWIiOiJ4In0."}
    assert httpx.get(f"{BASE_URL}/api/v1{path}", headers=forged).status_code == 401

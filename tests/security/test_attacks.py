"""Attacks on the running application, through the gateway. See docs/TESTING.md.

The tests of the services cover the rules in detail. These check that nothing is left open when all of it runs together.
"""

import base64
import json
import os
import re
import time
import uuid
from pathlib import Path

import httpx
import pytest

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8080")
OPEN = {("GET", "/api/v1/auth/config"), ("GET", "/api/v1/auth/jwks"), ("POST", "/api/v1/auth/dev-login")}
API_DOCS = Path(__file__).parents[2] / "docs" / "API_DOCUMENTATION.md"
FIELDS = {
    "title": "Security test",
    "category": "policy",
    "department": "Testing",
    "allowed_roles": ["clinician"],
    "effective_date": "2026-01-01",
    "review_date": "2030-01-01",
}
HEADING = re.compile(r"^### (GET|POST|PUT|PATCH|DELETE) (/api/v1\S*)", re.MULTILINE)
ENDPOINTS = HEADING.findall(API_DOCS.read_text(encoding="utf-8"))


class PatientClient(httpx.Client):
    """Waits when the gateway's own request limit is reached, because these tests send many requests quickly."""

    def send(self, request, **options):
        while True:
            response = super().send(request, **options)
            if response.status_code != 429 or "nginx" not in response.text:
                return response
            time.sleep(0.5)


@pytest.fixture(scope="module")
def anonymous():
    with PatientClient(base_url=BASE_URL, timeout=30, trust_env=False) as client:
        yield client


@pytest.fixture(scope="module")
def token(anonymous):
    def sign_in(username):
        return anonymous.post("/api/v1/auth/dev-login", json={"username": username}).json()["access_token"]

    return sign_in


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_the_list_of_endpoints_is_not_empty():
    assert len(ENDPOINTS) > 30


@pytest.mark.parametrize(("method", "path"), ENDPOINTS)
def test_every_endpoint_refuses_a_request_without_a_token(anonymous, method, path):
    if (method, path) in OPEN:
        pytest.skip("open on purpose")
    # 404 comes from the gateway, for the endpoints that only services may use.
    status = anonymous.request(method, re.sub(r"\{\w+\}", str(uuid.uuid4()), path), json={}).status_code
    assert status in (401, 404)


def test_a_token_can_not_be_changed_or_signed_by_someone_else(anonymous, token):
    header, claims, signature = token("nurse").split(".")
    changed = json.loads(base64.urlsafe_b64decode(claims + "=="))
    changed["roles"] = ["reviewer_admin"]
    forged = base64.urlsafe_b64encode(json.dumps(changed).encode()).decode().rstrip("=")
    no_signature = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').decode().rstrip("=")
    for attempt in (f"{header}.{forged}.{signature}", f"{no_signature}.{forged}.", f"{header}.{claims}.", "x"):
        assert anonymous.get("/api/v1/users", headers=bearer(attempt)).status_code == 401


@pytest.mark.parametrize("username", ["nurse", "researcher", "claims", "authorization"])
def test_only_reviewers_reach_the_pages_of_the_administrator(anonymous, token, username):
    headers = bearer(token(username))
    for path in (
        "users",
        "audit-events",
        "audit-events/check",
        "audit-events/summary",
        "knowledge-gaps",
        "evaluations",
    ):
        assert anonymous.get(f"/api/v1/{path}", headers=headers).status_code == 403, path


def test_another_persons_conversation_looks_as_if_it_did_not_exist(anonymous, token):
    nurse, reviewer = bearer(token("nurse")), bearer(token("reviewer"))
    answer = anonymous.post("/api/v1/chat", json={"question": "What is the parking fee?"}, headers=nurse)
    assert answer.status_code == 200
    conversation, message = answer.json()["conversation_id"], answer.json()["message"]["id"]
    foreign = anonymous.get(f"/api/v1/conversations/{conversation}", headers=reviewer)
    missing = anonymous.get(f"/api/v1/conversations/{uuid.uuid4()}", headers=reviewer)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json()["error"]["code"] == missing.json()["error"]["code"]
    rating = anonymous.put(f"/api/v1/messages/{message}/feedback", json={"rating": "up"}, headers=reviewer)
    assert rating.status_code == 404
    going_on = {"question": "And on Sunday?", "conversation_id": conversation}
    assert anonymous.post("/api/v1/chat", json=going_on, headers=reviewer).status_code == 404


@pytest.mark.parametrize("text", ["' OR 1=1 --", '" OR "" = "', "*:*", "a' ; drop table users; --", "%", "\u0000"])
def test_search_text_is_never_a_command(anonymous, token, text):
    headers = bearer(token("nurse"))
    search = anonymous.post("/api/v1/search", json={"query": text}, headers=headers)
    history = anonymous.get("/api/v1/conversations", params={"search": text}, headers=headers)
    assert search.status_code in (200, 422)
    assert history.status_code in (200, 422)


@pytest.mark.parametrize("name", ["../../etc/passwd.md", "..\\..\\windows\\win.md", "a\r\nSet-Cookie: x=y.md"])
def test_a_file_name_can_not_leave_its_folder(anonymous, token, name):
    headers = bearer(token("knowledge"))
    files = {"file": (name, b"# Test\nThis is a test.", "text/markdown")}
    response = anonymous.post("/api/v1/documents", data=FIELDS, files=files, headers=headers)
    if response.is_success:
        stored = response.json()["versions"][0]["file_name"]
        assert not set(stored) & set("/\\\r\n"), stored
    else:
        assert response.status_code == 422


def test_a_program_dressed_as_a_pdf_is_refused(anonymous, token):
    files = {"file": ("guide.pdf", b"MZ\x90\x00\x03" + b"\x00" * 200, "application/pdf")}
    response = anonymous.post("/api/v1/documents", data=FIELDS, files=files, headers=bearer(token("knowledge")))
    assert response.status_code in (415, 422)


def test_the_gateway_shows_no_internal_pages(anonymous):
    if BASE_URL.startswith("https"):
        pytest.skip("local only")
    for path in ("/api/v1/docs", "/api/v1/metrics", "/api/v1/openapi.json", "/api/v1/health/postgres", "/api/v1/"):
        assert anonymous.get(path).status_code == 404, path
    for path in ("/metrics", "/docs", "/openapi.json", "/.env", "/../.env", "/assets/../../.env"):
        page = anonymous.get(path)
        # The web server answers unknown addresses with the page itself.
        assert page.status_code in (400, 404) or 'id="root"' in page.text, path


def test_errors_hide_internal_details(anonymous, token):
    headers = bearer(token("nurse")) | {"Content-Type": "application/json"}
    for body in (b"{", b"[]", b'{"question": 1}', b'{"question": "' + b"x" * 100_000 + b'"}'):
        response = anonymous.post("/api/v1/chat", content=body, headers=headers)
        assert response.status_code in (400, 413, 422)
        assert not re.search(r"Traceback|sqlalchemy|File \"|site-packages", response.text)


def test_other_websites_can_not_use_the_api(anonymous, token):
    headers = bearer(token("nurse")) | {"Origin": "https://evil.example"}
    assert "access-control-allow-origin" not in anonymous.get("/api/v1/users/me", headers=headers).headers


def test_too_many_questions_are_refused(anonymous, token):
    headers = bearer(token("researcher"))
    question = {"question": "Which medicine should I give this patient?"}  # Refused at once, so this is quick.
    answers = [anonymous.post("/api/v1/chat", json=question, headers=headers).status_code for _ in range(45)]
    assert 429 in answers
    assert set(answers) <= {200, 429}
    time.sleep(60 - time.time() % 60)  # The limit is counted per minute, and other tests use the same demo user.

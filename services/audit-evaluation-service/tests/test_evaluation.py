import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.config import Settings
from app.langfuse import LangfuseScores
from app.main import create_app
from app.models import Base
from app.schemas import EvaluationSample
from medinexus_shared.messaging import InMemoryEventBus
from medinexus_shared.security import Role
from medinexus_shared.testing import as_user, install_fake_auth

ADMIN = as_user("admin", Role.REVIEWER_ADMIN)
SAMPLE = {
    "question": "When is the team called?",
    "answer": "Within 15 minutes [1].",
    "outcome": "answered",
    "expected_outcome": "answered",
    "reference": "Within 15 minutes.",
    "contexts": ["Call the team within 15 minutes."],
    "sections": ["Sepsis | Escalation", "Hygiene | Audits"],
    "reference_sections": ["Sepsis | Escalation"],
}
BODY = {"dataset": "test", "answered_by": "a model", "samples": [SAMPLE]}


class FakeScorer:
    name = "fake"

    def __init__(self, *scores):
        self.scores = list(scores)

    def score(self, sample):
        scores = self.scores.pop(0)
        if isinstance(scores, Exception):
            raise scores
        return scores


def client_with(*scores):
    app = create_app(Settings(_env_file=None, event_bus="memory"), InMemoryEventBus(), lambda: FakeScorer(*scores))
    install_fake_auth(app)
    Base.metadata.create_all(app.state.session_factory.kw["bind"])
    return TestClient(app)


def run(client, *samples):
    started = client.post("/api/v1/evaluations", json=BODY | {"samples": list(samples)}, headers=ADMIN)
    assert started.status_code == 202, started.text
    for _ in range(100):
        result = client.get(f"/api/v1/evaluations/{started.json()['id']}", headers=ADMIN).json()
        if result["status"] != "running":
            return result
        time.sleep(0.02)
    raise AssertionError("the evaluation didn't finish")


def test_averages_leave_out_what_could_not_be_calculated():
    with client_with({"faithfulness": 1.0}, {"faithfulness": None}, {"faithfulness": 0.5}) as client:
        result = run(client, SAMPLE, SAMPLE, SAMPLE)
        assert result["averages"] == {"expected_outcome": 1.0, "faithfulness": 0.75}
        assert result["results"][1]["scores"]["faithfulness"] is None
        [listed] = client.get("/api/v1/evaluations", headers=ADMIN).json()
        assert (listed["status"], listed["judge"], listed["sample_count"]) == ("completed", "fake", 3)


def test_a_refusal_is_judged_by_its_outcome_only():
    with client_with() as client:
        refused = SAMPLE | {"outcome": "blocked", "expected_outcome": "blocked"}
        wrong = SAMPLE | {"outcome": "insufficient_evidence"}
        assert run(client, refused, wrong)["averages"] == {"expected_outcome": 0.5}


def test_a_crash_is_reported_without_details():
    with client_with(RuntimeError("secret detail")) as client:
        result = run(client, SAMPLE)
        assert result["status"] == "failed"
        assert "secret" not in result["error"]


def test_only_administrators_may_evaluate():
    with client_with() as client:
        nurse = as_user("n", Role.CLINICIAN)
        assert client.post("/api/v1/evaluations", json=BODY, headers=nurse).status_code == 403
        assert client.get("/api/v1/evaluations", headers=nurse).status_code == 403


def test_scores_go_to_the_trace_in_langfuse():
    seen = []

    def respond(request):
        seen.append((request.headers["Authorization"], json.loads(request.content)))
        return httpx.Response(200)

    settings = Settings(
        _env_file=None,
        langfuse_base_url="http://langfuse",
        langfuse_public_key="pk",
        langfuse_secret_key=SecretStr("sk"),
    )
    LangfuseScores(settings, httpx.MockTransport(respond)).send("a" * 32, "run", {"faithfulness": 1.0, "other": None})
    [(authorization, body)] = seen
    assert authorization == "Basic cGs6c2s="
    assert (body["traceId"], body["name"], body["value"]) == ("a" * 32, "faithfulness", 1.0)


def test_a_judge_needs_an_address_and_a_model():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, judge_provider="azure")


# RAGAS itself


@pytest.fixture
def judge():
    """A server with the OpenAI API. It agrees with everything, in the form that each request asks for."""

    def example(schema, definitions):
        if "$ref" in schema:
            return example(definitions[schema["$ref"].split("/")[-1]], definitions)
        if schema.get("type") == "object":
            made = {name: example(part, definitions) for name, part in schema["properties"].items()}
            return made | ({"noncommittal": 0} if "noncommittal" in made else {})
        if schema.get("type") == "array":
            return [example(schema["items"], definitions)]
        return {"integer": 1, "number": 1, "boolean": True}.get(schema.get("type"), "text")

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.server.paths.append(self.path)
            if self.path.endswith("/embeddings"):
                count = len(body["input"]) if isinstance(body["input"], list) else 1
                reply = {"object": "list", "model": "m", "usage": {"prompt_tokens": 1, "total_tokens": 1}}
                reply["data"] = [{"object": "embedding", "index": i, "embedding": [1.0, 0.0]} for i in range(count)]
            else:
                text = "\n".join(m["content"] for m in body["messages"])
                self.server.requests.append(body)
                schema = body.get("response_format", {}).get("json_schema", {}).get("schema") or _schema_in(text)
                content = json.dumps(example(schema, schema.get("$defs", {})))
                message = {"role": "assistant", "content": content}
                reply = {"id": "1", "object": "chat.completion", "created": 1, "model": "m"}
                reply["choices"] = [{"index": 0, "finish_reason": "stop", "message": message}]
                reply["usage"] = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
            data = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_): ...

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.paths, server.requests = [], []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


def _schema_in(text):
    """The first JSON object in the prompt that is a schema with properties."""
    decoder = json.JSONDecoder()
    for start in (i for i, letter in enumerate(text) if letter == "{"):
        try:
            found, _ = decoder.raw_decode(text[start:])
        except ValueError:
            continue
        if isinstance(found, dict) and "properties" in found:
            return found
    raise AssertionError("no schema in the prompt")


def test_sections_are_scored_without_a_language_model():
    pytest.importorskip("ragas")
    from app.scoring import SectionScorer

    scores = SectionScorer().score(EvaluationSample(**SAMPLE))
    assert scores == {"section_precision": 0.5, "section_recall": 1.0}


def test_ragas_metrics_with_a_judge(judge):
    pytest.importorskip("ragas")
    from app.scoring import RagasScorer

    settings = Settings(
        _env_file=None,
        judge_provider="openai_compatible",
        judge_base_url=f"http://127.0.0.1:{judge.server_port}/v1",
        judge_model="judge",
        judge_embedding_model="embedding",
    )
    scores = RagasScorer(settings).score(EvaluationSample(**SAMPLE))
    names = ("faithfulness", "context_precision", "context_recall", "answer_relevancy")
    assert {name: scores[name] for name in names} == dict.fromkeys(names, 1.0)


def test_an_unreachable_judge_gives_no_score_instead_of_zero():
    pytest.importorskip("ragas")
    from app.scoring import RagasScorer

    settings = Settings(
        _env_file=None, judge_provider="openai_compatible", judge_base_url="http://127.0.0.1:9/v1", judge_model="judge"
    )
    scores = RagasScorer(settings).score(EvaluationSample(**SAMPLE))
    assert scores["faithfulness"] is None
    assert scores["section_recall"] == 1.0

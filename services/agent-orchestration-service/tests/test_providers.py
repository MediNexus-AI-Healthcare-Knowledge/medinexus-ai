"""Exercises the LLM and Content Safety adapters against local fakes of their HTTP APIs. No Azure is involved."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest
from helpers import hit

from app.adapters.content_safety import AzureContentSafety
from app.adapters.language_model import ChatModel
from app.config import Settings
from app.schemas import Intent
from medinexus_shared.schemas import ApiError


@pytest.fixture
def llm():
    """A server with the OpenAI chat API. Tests queue replies and read the requests."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            server.requests.append((self.path, self.headers["Authorization"], json.loads(body)))
            reply = server.replies.pop(0)
            message = {"role": "assistant", "content": json.dumps(reply)}
            data = json.dumps(
                {
                    "id": "1",
                    "object": "chat.completion",
                    "created": 1,
                    "model": "test-model",
                    "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                }
            ).encode()
            self.send_response(200 if reply is not None else 400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args): ...

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.requests, server.replies = [], []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    settings = Settings(
        _env_file=None,
        llm_provider="openai_compatible",
        llm_base_url=f"http://127.0.0.1:{server.server_port}/v1",
        llm_model="test-model",
        llm_api_key="test-key",
    )
    server.model = ChatModel(settings)
    yield server
    server.shutdown()


def test_classify(llm):
    llm.replies.append({"intent": "research", "standalone_question": "What do studies say about sepsis?"})
    result = llm.model.classify("What do studies say?", [{"role": "user", "content": "Tell me about sepsis"}])
    assert (result.intent, result.standalone_question) == (Intent.RESEARCH, "What do studies say about sepsis?")
    path, key, body = llm.requests[0]
    assert (path, key, body["model"]) == ("/v1/chat/completions", "Bearer test-key", "test-model")
    assert body["response_format"]["type"] == "json_schema"
    assert "Tell me about sepsis" in body["messages"][1]["content"]


def test_draft_sends_numbered_sources_and_reasons(llm):
    llm.replies.append({"sufficient": True, "answer": "Fact [1]."})
    assert llm.model.draft("Q?", [hit("Source text.")], ["wrong number"]).answer == "Fact [1]."
    sent = llm.requests[0][2]["messages"][1]["content"]
    assert '<source number="1"' in sent
    assert "wrong number" in sent


def test_statement_that_was_not_checked_is_unsupported(llm):
    llm.replies.append({"checks": [{"statement": 1, "supported": True}, {"statement": 2, "supported": False}]})
    assert llm.model.unsupported(["a", "b", "c"], [hit("text")]) == [1, 2]


def test_llm_failure_is_reported_as_unavailable(llm):
    llm.replies.append(None)
    with pytest.raises(ApiError) as error:
        llm.model.draft("Q?", [hit("text")], [])
    assert error.value.code == "llm_unavailable"


def safety(respond):
    settings = Settings(
        _env_file=None,
        content_safety_provider="azure",
        content_safety_endpoint="https://safety.test/",
        content_safety_key="key",
    )
    return AzureContentSafety(settings, httpx.MockTransport(respond))


def respond_with(attack=False, severity=0, documents=()):
    def respond(request):
        assert request.headers["Ocp-Apim-Subscription-Key"] == "key"
        if request.url.path == "/contentsafety/text:shieldPrompt":
            found = [{"attackDetected": "evil" in d} for d in json.loads(request.content)["documents"]]
            body = {"userPromptAnalysis": {"attackDetected": attack}, "documentsAnalysis": found}
        else:
            assert request.url.path == "/contentsafety/text:analyze"
            body = {"categoriesAnalysis": [{"category": "Violence", "severity": severity}]}
        return httpx.Response(200, json=body)

    return respond


def test_content_safety_screening():
    assert safety(respond_with()).screen_question("hello").allowed
    assert safety(respond_with(attack=True)).screen_question("hello").reason == "prompt_injection"
    assert safety(respond_with(severity=4)).screen_question("hello").reason == "violence"
    assert safety(respond_with(severity=2)).screen_answer("hello").allowed
    assert safety(respond_with()).flag_passages("q", ["ok"] * 6 + ["evil"]) == [False] * 6 + [True]


def test_content_safety_outage_fails_closed():
    with pytest.raises(ApiError) as error:
        safety(lambda request: httpx.Response(500)).screen_question("hello")
    assert error.value.status_code == 503

"""Exercises the LLM and Content Safety adapters against local fakes of their HTTP APIs. No Azure is involved."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest
from helpers import hit
from pydantic import SecretStr

from app.adapters.content_safety import AzureContentSafety
from app.adapters.language_model import ChatModel
from app.adapters.pubmed import PubMedClient
from app.adapters.service_client import ServiceClient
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
    llm.replies.append({"sufficient": True, "answer": "Fact [1, 2].", "sources_disagree": True})
    draft = llm.model.draft("Q?", [hit("Source text.")], ["wrong number"])
    assert (draft.answer, draft.sources_disagree) == ("Fact [1][2].", True)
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


def test_read_case_keeps_only_what_was_stated(llm):
    reply = dict.fromkeys(
        ("number", "service_code", "description", "date_of_service", "authorization_number", "supporting_information")
    )
    llm.replies.append(reply | {"action": "start", "member_reference": "TEST-1234", "amount": 800, "urgent": False})
    request = llm.model.read_case("claims", "Start a claim for TEST-1234, 800 dollars")
    assert (request.action, request.fields) == ("start", {"member_reference": "TEST-1234", "amount": 800})


PUBMED_XML = b"""<?xml version="1.0"?>
<PubmedArticleSet>
  <PubmedArticle><MedlineCitation><PMID>111</PMID><Article>
    <Journal><JournalIssue><PubDate><Year>2025</Year><Month>Mar</Month></PubDate></JournalIssue>
      <ISOAbbreviation>J Test</ISOAbbreviation></Journal>
    <ArticleTitle>A <i>sepsis</i> trial.</ArticleTitle>
    <Abstract><AbstractText Label="METHODS">We did <b>one</b> trial.</AbstractText>
      <AbstractText Label="RESULTS">It worked.</AbstractText></Abstract>
    <AuthorList><Author><LastName>Doe</LastName></Author><Author><LastName>Roe</LastName></Author></AuthorList>
  </Article></MedlineCitation></PubmedArticle>
  <PubmedArticle><MedlineCitation><PMID>222</PMID><Article><ArticleTitle>No abstract</ArticleTitle>
  </Article></MedlineCitation></PubmedArticle>
</PubmedArticleSet>"""


def pubmed(respond, key=None):
    return PubMedClient("https://pubmed.test/eutils", key, 5, httpx.MockTransport(respond), retry_wait=0)


def test_pubmed_search_and_parsing():
    seen = []

    def respond(request):
        seen.append(request.url)
        if request.url.path.endswith("esearch.fcgi"):
            return httpx.Response(200, json={"esearchresult": {"idlist": ["111", "222"]}})
        return httpx.Response(200, content=PUBMED_XML)

    [article] = pubmed(respond).search(["sepsis", "screening"])
    assert seen[0].params["term"] == "sepsis AND screening AND hasabstract"
    assert seen[1].params["id"] == "111,222"
    assert article.title == "A sepsis trial."
    assert article.content == "We did one trial. It worked."
    assert article.publication == "Doe et al., J Test, 2025"
    assert article.url == "https://pubmed.ncbi.nlm.nih.gov/111/"


def test_pubmed_without_results_and_outage():
    assert pubmed(lambda r: httpx.Response(200, json={"esearchresult": {"idlist": []}})).search(["x"]) == []
    with pytest.raises(ApiError) as error:
        pubmed(lambda r: httpx.Response(500), SecretStr("private-key")).search(["x"])
    assert error.value.code == "pubmed_unavailable"
    assert "private-key" not in str(error.value)


def test_pubmed_tries_again_when_the_request_limit_is_reached():
    replies = [httpx.Response(429), httpx.Response(200, json={"esearchresult": {"idlist": []}})]
    assert pubmed(lambda r: replies.pop(0)).search(["x"]) == []
    assert replies == []


def test_pubmed_does_not_repeat_a_wrong_request():
    replies = [httpx.Response(400)]
    with pytest.raises(ApiError):
        pubmed(lambda r: replies.pop(0)).search(["x"])


@pytest.mark.parametrize(("status", "code"), [(403, "forbidden"), (500, "workflow_unavailable")])
def test_service_client_errors(status, code):
    body = {"error": {"code": "forbidden", "message": "No."}}
    client = ServiceClient(
        "http://test", "Workflow service", httpx.MockTransport(lambda r: httpx.Response(status, json=body))
    )
    with pytest.raises(ApiError) as error:
        client.call("GET", "/claims", "token")
    assert error.value.code == code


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

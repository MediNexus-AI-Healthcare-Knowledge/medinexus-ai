import json
import logging
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from medinexus_shared.logging.setup import JsonFormatter
from medinexus_shared.messaging import InMemoryEventBus
from medinexus_shared.schemas import Event, EventType
from medinexus_shared.utilities import key_vault
from medinexus_shared.utilities.app import create_service_app
from medinexus_shared.utilities.http import outgoing_headers
from medinexus_shared.utilities.settings import BaseServiceSettings
from medinexus_shared.utilities.telemetry import _Selected, detached_span, span

TRACE = "4bf92f3577b34da6a3ce929d0e0e4736"
INCOMING = {"traceparent": f"00-{TRACE}-00f067aa0ba902b7-01"}
everything, only_agents, without_content = (InMemorySpanExporter() for _ in range(3))


@pytest.fixture(scope="module", autouse=True)
def provider():
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(everything))
    provider.add_span_processor(SimpleSpanProcessor(_Selected(only_agents, agents_only=True)))
    provider.add_span_processor(SimpleSpanProcessor(_Selected(without_content, agents_only=False)))
    trace.set_tracer_provider(provider)


@pytest.fixture(autouse=True)
def clear():
    for exporter in (everything, only_agents, without_content):
        exporter.clear()


def test_request_event_and_next_call_share_one_trace():
    bus, sent = InMemoryEventBus(), []
    bus.subscribe(EventType.KNOWLEDGE_GAP, lambda event: sent.append(outgoing_headers("token")))
    app = create_service_app("test", "", BaseServiceSettings(_env_file=None), None, lambda app: {})

    @app.get("/things/{name}")
    def thing(name: str):
        bus.publish(Event(event_type=EventType.KNOWLEDGE_GAP, producer="test"))

    client = TestClient(app)
    client.get("/things/private-name", headers=INCOMING)
    client.get("/health")
    handled, request = everything.get_finished_spans()
    assert (request.name, handled.name) == ("GET /things/{name}", "handle knowledge.gap")
    assert trace.format_trace_id(request.context.trace_id) == TRACE
    assert handled.parent.span_id == request.context.span_id
    assert sent[0]["traceparent"].split("-")[1] == TRACE
    assert "private-name" not in str(request.attributes)


def test_error_text_is_not_recorded():
    with pytest.raises(ValueError), span("work"):
        raise ValueError("private text")
    [failed] = everything.get_finished_spans()
    assert failed.status.description == "ValueError"
    assert failed.events == ()


def test_content_goes_only_with_the_agents_spans():
    with span("request"), detached_span("chat", agents=True, **{"langfuse.trace.input": "question"}) as (_, parent):  # noqa: SIM117
        with span("knowledge", parent=parent, agents=True):
            pass
    assert [s.name for s in only_agents.get_finished_spans()] == ["knowledge", "chat"]
    assert only_agents.get_finished_spans()[1].attributes == {"langfuse.trace.input": "question"}
    assert [dict(s.attributes) for s in without_content.get_finished_spans()] == [{}, {}, {}]


def test_log_lines_name_the_trace():
    with span("work", parent=INCOMING):
        line = JsonFormatter("test").format(logging.makeLogRecord({"msg": "hello"}))
    assert json.loads(line)["trace_id"] == TRACE


def test_key_vault_fills_missing_secrets_only(monkeypatch):
    asked = {}

    def read(url, names):
        asked.update(names)
        return {"langfuse_secret_key": "from-vault"}

    monkeypatch.setattr(key_vault, "read_secrets", read)
    monkeypatch.setenv("KEY_VAULT_URL", "https://vault")
    monkeypatch.setenv("KEY_VAULT_PREFIX", "test-service")
    monkeypatch.setenv("REDIS_URL", "redis://from-environment")
    settings = BaseServiceSettings(_env_file=None)
    assert settings.langfuse_secret_key.get_secret_value() == "from-vault"
    assert settings.redis_url.get_secret_value() == "redis://from-environment"
    assert asked == {
        "service_client_secret": "test-service-service-client-secret",
        "langfuse_secret_key": "test-service-langfuse-secret-key",
        "servicebus_connection_string": "test-service-servicebus-connection-string",
    }


def test_key_vault_is_not_used_by_default(monkeypatch):
    monkeypatch.setattr(key_vault, "read_secrets", lambda *_: pytest.fail("not expected"))
    BaseServiceSettings(_env_file=None)


def test_key_vault_treats_a_forbidden_secret_as_absent(monkeypatch):
    from azure.core.exceptions import HttpResponseError
    from azure.keyvault.secrets import SecretClient

    def get_secret(_, name):
        if name == "mine":
            return SimpleNamespace(value="secret")
        error = HttpResponseError("no")
        error.status_code = 403 if name == "other" else 500
        raise error

    monkeypatch.setattr(SecretClient, "get_secret", get_secret)
    assert key_vault.read_secrets("https://vault.example", {"a": "mine", "b": "other"}) == {"a": "secret"}
    with pytest.raises(HttpResponseError):
        key_vault.read_secrets("https://vault.example", {"c": "broken"})

import json
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from medinexus_shared.logging import mask_identifiers
from medinexus_shared.logging.setup import JsonFormatter
from medinexus_shared.utilities.app import create_service_app
from medinexus_shared.utilities.database import create_session_factory
from medinexus_shared.utilities.settings import BaseServiceSettings


def make_app(checks):
    app = create_service_app("test-service", "", BaseServiceSettings(_env_file=None), None, lambda _: checks)

    @app.get("/fail")
    def fail():
        raise RuntimeError("secret detail")

    return app


def test_unexpected_error_hides_detail_and_keeps_correlation_id():
    client = TestClient(make_app({}))
    response = client.get("/fail", headers={"X-Correlation-ID": "abc-12345"})
    assert response.status_code == 500
    assert "secret" not in response.text
    assert response.json()["error"]["correlation_id"] == "abc-12345"
    assert response.headers["X-Correlation-ID"] == "abc-12345"


def test_unsafe_correlation_id_is_replaced():
    response = TestClient(make_app({})).get("/health", headers={"X-Correlation-ID": "bad id {}"})
    assert response.headers["X-Correlation-ID"] != "bad id {}"


def test_readiness_reports_a_broken_dependency():
    def broken():
        raise ConnectionError

    response = TestClient(make_app({"database": broken, "events": lambda: None})).get("/health/ready")
    assert response.status_code == 503
    assert response.json()["dependencies"] == {"database": "unavailable", "events": "ok"}


def test_metrics_use_the_route_template():
    client = TestClient(make_app({}))
    client.get("/health")
    client.get("/some/unknown/path")
    text = client.get("/metrics").text
    assert 'route="/health"' in text
    assert "unknown/path" not in text


def test_development_sign_in_is_refused_when_deployed():
    with pytest.raises(ValueError, match="AUTH_MODE"):
        BaseServiceSettings(_env_file=None, environment="production")


def test_log_output_is_json_with_identifiers_masked():
    record = logging.makeLogRecord({"msg": "from ana@example.com", "patient": "MRN: 12345678", "count": 3})
    entry = json.loads(JsonFormatter("test").format(record))
    assert entry["message"] == "from [email]"
    assert entry["patient"] == "[record-id]"
    assert entry["count"] == 3


@pytest.mark.parametrize("text", ["within 15 minutes", "2026-01-01", "score below 85 percent", "version 1.2.3"])
def test_ordinary_text_is_not_masked(text):
    assert mask_identifiers(text) == text


def test_database_errors_never_hold_the_values():
    with create_session_factory("sqlite://")() as session, pytest.raises(OperationalError) as error:
        session.execute(text("select :value from missing"), {"value": "Private question"})
    assert "Private question" not in str(error.value)

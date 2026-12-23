import pytest
from fastapi.testclient import TestClient
from jwt import PyJWKSet

from app.config import Settings
from app.main import create_app
from app.models import Base


@pytest.fixture
def client(tmp_path):
    settings = Settings(
        _env_file=None,
        dev_signing_key_path=tmp_path / "key.pem",
        service_client_secret="local-secret",
        event_bus="memory",
    )
    app = create_app(settings)
    Base.metadata.create_all(app.state.session_factory.kw["bind"])
    keys = PyJWKSet.from_dict(app.state.dev_issuer.jwks())
    app.state.token_verifier.signing_key = lambda token: keys.keys[0].key
    with TestClient(app) as client:
        yield client


def login(client, username):
    token = client.post("/api/v1/auth/dev-login", json={"username": username}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_demo_user_signs_in_and_gets_a_profile(client):
    headers = login(client, "nurse")
    for _ in range(2):
        profile = client.get("/api/v1/users/me", headers=headers).json()
    assert profile["roles"] == ["clinician"]
    assert len(client.get("/api/v1/users", headers=login(client, "reviewer")).json()) == 1


def test_unknown_demo_user_is_refused(client):
    assert client.post("/api/v1/auth/dev-login", json={"username": "root"}).status_code == 401


def test_only_admins_list_users(client):
    assert client.get("/api/v1/users", headers=login(client, "nurse")).status_code == 403
    assert client.get("/api/v1/users").status_code == 401


def test_service_token_needs_the_secret(client):
    url = "/api/v1/auth/service-token"
    assert client.post(url, json={"client_id": "x", "client_secret": "wrong"}).status_code == 401
    assert client.post(url, json={"client_id": "x", "client_secret": "local-secret"}).status_code == 200


def test_service_token_is_refused_when_no_secret_is_configured(client):
    from pydantic import SecretStr

    client.app.state.settings.service_client_secret = SecretStr("")
    body = {"client_id": "x", "client_secret": ""}
    assert client.post("/api/v1/auth/service-token", json=body).status_code == 401


def test_private_key_is_not_published(client):
    key = client.get("/api/v1/auth/jwks").json()["keys"][0]
    assert not {"d", "p", "q"} & set(key)


def test_development_endpoints_are_off_with_entra():
    entra = {"entra_tenant_id": "tenant", "entra_client_id": "client", "entra_api_scope": "api://client/access_as_user"}
    settings = Settings(_env_file=None, auth_mode="entra", **entra)
    with TestClient(create_app(settings)) as client:
        assert client.post("/api/v1/auth/dev-login", json={"username": "nurse"}).status_code == 404
        assert client.get("/api/v1/auth/config").json()["mode"] == "entra"


def test_incomplete_entra_settings_stop_the_service():
    with pytest.raises(ValueError, match="ENTRA_API_SCOPE"):
        Settings(_env_file=None, auth_mode="entra", entra_tenant_id="tenant", entra_client_id="client")

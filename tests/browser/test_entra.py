"""The Entra ID sign-in of the page, with a stand-in for Microsoft's sign-in pages.

The page, its Microsoft library and the services are real. The browser's requests to login.microsoftonline.com are
answered here, and the access token is one of the development sign-in. This doesn't test a real Entra ID tenant.
"""

import base64
import json
import time
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from playwright.sync_api import expect
from test_pages import BASE_URL, browser  # noqa: F401

TENANT = "11111111-1111-1111-1111-111111111111"
CLIENT = "22222222-2222-2222-2222-222222222222"
SCOPE = f"api://{CLIENT}/access_as_user"
AUTHORITY = f"https://login.microsoftonline.com/{TENANT}"
CORS = {"Access-Control-Allow-Origin": "*"}


def encoded(value) -> str:
    return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()


class StandInMicrosoft:
    def __init__(self, access_token: str):
        self.access_token = access_token
        self.nonce = ""
        self.grants: list[str] = []

    def answer(self, route):
        url = urlsplit(route.request.url)
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        if url.path.endswith("/openid-configuration"):
            endpoints = {
                "issuer": f"{AUTHORITY}/v2.0",
                "authorization_endpoint": f"{AUTHORITY}/oauth2/v2.0/authorize",
                "token_endpoint": f"{AUTHORITY}/oauth2/v2.0/token",
                "end_session_endpoint": f"{AUTHORITY}/oauth2/v2.0/logout",
                "jwks_uri": f"{AUTHORITY}/discovery/v2.0/keys",
            }
            route.fulfill(json=endpoints, headers=CORS)
        elif url.path.endswith("/authorize"):
            assert query["response_type"] == "code" and query["code_challenge_method"] == "S256"
            assert SCOPE in query["scope"].split()
            self.nonce = query["nonce"]
            reply = urlencode({"code": "test-code", "state": query["state"]})
            route.fulfill(status=302, headers={"Location": f"{query['redirect_uri']}#{reply}"})
        elif url.path.endswith("/token"):
            form = {key: values[0] for key, values in parse_qs(route.request.post_data).items()}
            self.grants.append(form["grant_type"])
            route.fulfill(json=self.tokens(), headers=CORS)
        elif url.path.endswith("/logout"):
            route.fulfill(body="Signed out of Microsoft", content_type="text/html")
        else:
            route.fulfill(status=404, headers=CORS)

    def tokens(self) -> dict:
        now = int(time.time())
        user = {"oid": "user", "sub": "user", "tid": TENANT, "preferred_username": "nurse@example.com", "name": "Nurse"}
        claims = user | {
            "aud": CLIENT, "iss": f"{AUTHORITY}/v2.0", "nonce": self.nonce, "iat": now, "nbf": now, "exp": now + 3600,
        }  # fmt: skip
        return {
            "token_type": "Bearer",
            "scope": SCOPE,
            # Shorter than the five minutes before the end at which MSAL renews a token, so the next request renews it.
            "expires_in": 200,
            "access_token": self.access_token,
            "refresh_token": "test-refresh-token",
            "id_token": f"{encoded({'alg': 'RS256', 'typ': 'JWT'})}.{encoded(claims)}.signature",
            "client_info": encoded({"uid": "user", "utid": TENANT}),
        }


@pytest.fixture
def entra(browser):  # noqa: F811
    context = browser.new_context()
    login = context.request.post(f"{BASE_URL}/api/v1/auth/dev-login", data={"username": "nurse"})
    if not login.ok:
        pytest.skip("The development sign-in is off.")
    microsoft = StandInMicrosoft(login.json()["access_token"])
    config = {"mode": "entra", "tenant_id": TENANT, "client_id": CLIENT, "api_scope": SCOPE}
    context.route("**/api/v1/auth/config", lambda route: route.fulfill(json=config))
    context.route("https://login.microsoftonline.com/**", microsoft.answer)
    yield context.new_page(), microsoft
    context.close()


def test_signing_in_renewing_the_token_and_signing_out(entra):
    page, microsoft = entra
    page.goto(BASE_URL)
    page.get_by_role("button", name="Sign in with Microsoft").click()
    expect(page.get_by_role("heading", name="Welcome")).to_be_visible()
    assert microsoft.grants[0] == "authorization_code"

    page.reload()  # The session survives a reload, and the token that is about to expire is renewed.
    expect(page.get_by_role("heading", name="Welcome")).to_be_visible()
    assert "refresh_token" in microsoft.grants

    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_text("Signed out of Microsoft")).to_be_visible()

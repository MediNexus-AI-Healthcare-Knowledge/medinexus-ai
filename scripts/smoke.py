"""Checks a deployed environment from outside, without signing in. It changes nothing.

Usage: python scripts/smoke.py https://address
"""

import sys
import time

import httpx


def check(client: httpx.Client) -> list[str]:
    problems = []
    page = client.get("/")
    if page.status_code != 200 or 'id="root"' not in page.text:
        problems.append(f"the page answers with {page.status_code}")
    if "content-security-policy" not in page.headers:
        problems.append("the page has no content security policy")
    config = client.get("/api/v1/auth/config")
    if config.status_code != 200 or config.json().get("mode") != "entra":
        problems.append(f"Entra ID sign-in isn't active ({config.status_code})")
    for path in ("documents", "claims", "conversations", "audit-events", "users"):
        status = client.get(f"/api/v1/{path}").status_code
        if status != 401:
            problems.append(f"/{path} answers {status} without a token, and not 401")
    status = client.post("/api/v1/auth/dev-login", json={"username": "reviewer"}).status_code
    if status not in (401, 404):
        problems.append(f"the development sign-in answers {status}")
    return problems


def main() -> int:
    with httpx.Client(base_url=sys.argv[1], timeout=30) as client:
        for _ in range(10):
            try:
                problems = check(client)
            except httpx.HTTPError as error:
                problems = [f"no answer: {error}"]
            if not problems:
                print("ok")
                return 0
            time.sleep(15)
    print("\n".join(problems))
    return 1


if __name__ == "__main__":
    sys.exit(main())

"""Loads the sample documents through the public API, the way a person would.

Local development only. It signs in as the demo knowledge manager and the demo reviewer.
"""

import os
import sys
import time
from pathlib import Path

import httpx

SAMPLES = Path(__file__).parent.parent / "samples"
EVERYONE = ["clinician", "researcher", "claims_staff", "auth_coordinator", "knowledge_manager", "reviewer_admin"]
BILLING = ["claims_staff", "auth_coordinator", "knowledge_manager", "reviewer_admin"]

DOCUMENTS = [
    ("sepsis-sop-v1.pdf", "Sepsis Recognition and Escalation SOP", "sop", "Nursing", EVERYONE, "2025-01-01", None),
    (
        "emergency-sepsis-reference.pdf",
        "Emergency Department Sepsis Quick Reference",
        "clinical_guideline",
        "Emergency",
        EVERYONE,
        "2024-06-01",
        "2025-06-01",
    ),
    (
        "imaging-prior-authorization-policy.pdf",
        "Prior Authorization Policy for Advanced Imaging",
        "medical_policy",
        "Utilization Management",
        EVERYONE,
        "2026-01-01",
        None,
    ),
    (
        "claims-denial-procedure.pdf",
        "Claims Submission and Denial Management Procedure",
        "internal_document",
        "Billing",
        BILLING,
        "2026-01-01",
        None,
    ),
    ("hand-hygiene-sop.pdf", "Hand Hygiene SOP", "sop", "Infection Control", EVERYONE, "2026-01-01", None),
]
NEW_VERSION = ("sepsis-sop-v2.pdf", "2026-01-01")


class Session:
    def __init__(self, base_url: str, username: str):
        self.http = httpx.Client(base_url=f"{base_url}/api/v1", timeout=30, trust_env=False)
        token = self.call("POST", "/auth/dev-login", json={"username": username})["access_token"]
        self.http.headers["Authorization"] = f"Bearer {token}"

    def call(self, method: str, path: str, **kwargs):
        response = self.http.request(method, path, **kwargs)
        if response.is_error:
            raise SystemExit(f"{method} {path} failed with {response.status_code}: {response.text}")
        return response.json() if response.content else None


def wait_until(describe: str, check, seconds: int = 60):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if result := check():
            return result
        time.sleep(0.5)
    raise SystemExit(f"Timed out waiting for {describe}")


def upload(manager: Session, path: str, file_name: str, fields: dict) -> dict:
    data = (SAMPLES / file_name).read_bytes()
    return manager.call("POST", path, data=fields, files={"file": (file_name, data, "application/pdf")})


def approve(manager: Session, reviewer: Session, document: dict) -> None:
    version = document["versions"][-1]

    def state() -> dict:
        found = manager.call("GET", f"/documents/{document['id']}")
        current = next(v for v in found["versions"] if v["id"] == version["id"])
        if current["processing_status"] == "failed":
            raise SystemExit(f"{document['title']} failed: {current['processing_error']}")
        return current

    wait_until("indexing", lambda: state()["processing_status"] == "indexed")
    body = {"subject_type": "document_version", "subject_id": version["id"], "title": document["title"]}
    approval = manager.call("POST", "/approvals", json=body)
    reviewer.call("POST", f"/approvals/{approval['id']}/decision", json={"decision": "approved"})
    wait_until("approval", lambda: state()["approval_status"] == "approved")
    print(f"ready: {document['title']}, version {version['version_number']}")


def main() -> None:
    base_url = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("BASE_URL", "http://localhost:8080")
    manager, reviewer = Session(base_url, "knowledge"), Session(base_url, "reviewer")
    existing = {d["title"]: d for d in manager.call("GET", "/documents", params={"limit": 100})["items"]}
    sepsis = None
    for file_name, title, category, department, roles, effective, review in DOCUMENTS:
        if title in existing:
            print(f"already there: {title}")
            continue
        fields = {
            "title": title,
            "category": category,
            "department": department,
            "allowed_roles": roles,
            "effective_date": effective,
            **({"review_date": review} if review else {}),
        }
        document = upload(manager, "/documents", file_name, fields)
        approve(manager, reviewer, document)
        if file_name == "sepsis-sop-v1.pdf":
            sepsis = document
    if sepsis:
        file_name, effective = NEW_VERSION
        path = f"/documents/{sepsis['id']}/versions"
        approve(manager, reviewer, upload(manager, path, file_name, {"effective_date": effective}))


if __name__ == "__main__":
    main()

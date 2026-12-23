from typing import Literal

from .service_client import ServiceClient

CasePath = Literal["claims", "authorizations"]


class WorkflowClient(ServiceClient):
    """There is no method that submits a case. Only a person can do that, through the Workflow Service."""

    def __init__(self, base_url: str):
        super().__init__(base_url, "Workflow service")

    def create_draft(self, path: CasePath, fields: dict, user_token: str) -> dict:
        return self.call("POST", f"/{path}", user_token, json=fields)

    def find(self, path: CasePath, number: str | None, user_token: str) -> list[dict]:
        params = {"number": number} if number else {"limit": 5}
        return self.call("GET", f"/{path}", user_token, params=params)

    def refresh(self, path: CasePath, case_id: str, user_token: str) -> dict:
        return self.call("POST", f"/{path}/{case_id}/refresh", user_token)

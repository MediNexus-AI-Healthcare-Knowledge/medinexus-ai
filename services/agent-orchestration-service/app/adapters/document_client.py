from .service_client import ServiceClient


class DocumentClient(ServiceClient):
    def __init__(self, base_url: str):
        super().__init__(base_url, "Document service")

    def list(self, user_token: str) -> list[dict]:
        """The newest 100 documents that the user may see."""
        return self.call("GET", "/documents", user_token, params={"limit": 100})["items"]

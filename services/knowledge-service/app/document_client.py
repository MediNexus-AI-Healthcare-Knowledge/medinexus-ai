import httpx

from medinexus_shared.schemas import DocumentContent, ProcessingStatus, ProcessingStatusUpdate
from medinexus_shared.security.service_client import ServiceTokenProvider
from medinexus_shared.utilities.http import outgoing_headers


class DocumentClient:
    def __init__(self, base_url: str, tokens: ServiceTokenProvider):
        self._http = httpx.Client(base_url=f"{base_url}/api/v1/documents", timeout=30, trust_env=False)
        self._tokens = tokens

    def content(self, document_id: str, version_id: str) -> DocumentContent:
        response = self._http.get(
            f"/{document_id}/versions/{version_id}/content", headers=outgoing_headers(self._tokens.token())
        )
        response.raise_for_status()
        return DocumentContent.model_validate(response.json())

    def report(
        self, document_id: str, version_id: str, status: ProcessingStatus, chunks: int | None = None, error=None
    ) -> None:
        body = ProcessingStatusUpdate(status=status, chunk_count=chunks, error=error)
        response = self._http.put(
            f"/{document_id}/versions/{version_id}/processing-status",
            json=body.model_dump(mode="json"),
            headers=outgoing_headers(self._tokens.token()),
        )
        response.raise_for_status()

    def close(self) -> None:
        self._http.close()

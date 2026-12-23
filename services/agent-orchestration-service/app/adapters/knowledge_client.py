import logging

import httpx

from medinexus_shared.schemas import ApiError, SearchHit, SearchRequest, SearchResponse
from medinexus_shared.utilities.http import outgoing_headers

logger = logging.getLogger(__name__)


class KnowledgeClient:
    def __init__(self, base_url: str):
        self._http = httpx.Client(base_url=base_url, timeout=30, transport=httpx.HTTPTransport(retries=2))

    def search(self, query: str, top_k: int, user_token: str) -> list[SearchHit]:
        """Searches as the user, so the Knowledge Service applies the user's own permissions."""
        body = SearchRequest(query=query, top_k=top_k).model_dump(exclude_none=True)
        try:
            response = self._http.post("/api/v1/search", json=body, headers=outgoing_headers(user_token))
            response.raise_for_status()
        except httpx.HTTPError as exc:
            logger.error("knowledge search failed", extra={"reason": str(exc)})
            raise ApiError(
                503, "knowledge_unavailable", "Document search isn't available right now. Try again soon."
            ) from exc
        return SearchResponse.model_validate(response.json()).hits

    def close(self) -> None:
        self._http.close()

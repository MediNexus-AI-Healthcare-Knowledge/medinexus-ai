from medinexus_shared.schemas import SearchHit, SearchRequest, SearchResponse

from .service_client import ServiceClient


class KnowledgeClient(ServiceClient):
    def __init__(self, base_url: str):
        super().__init__(base_url, "Knowledge search")

    def search(self, query: str, top_k: int, user_token: str) -> list[SearchHit]:
        body = SearchRequest(query=query, top_k=top_k).model_dump(exclude_none=True)
        return SearchResponse.model_validate(self.call("POST", "/search", user_token, json=body)).hits

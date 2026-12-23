"""Azure AI Search adapter: keyword and vector search merged by the service, then semantic ranking."""

from datetime import date

from azure.core.credentials import AzureKeyCredential
from azure.identity import DefaultAzureCredential
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration,
    SearchableField,
    SearchField,
    SearchFieldDataType,
    SearchIndex,
    SemanticConfiguration,
    SemanticField,
    SemanticPrioritizedFields,
    SemanticSearch,
    SimpleField,
    VectorSearch,
    VectorSearchProfile,
)
from azure.search.documents.models import VectorizedQuery

from medinexus_shared.schemas import DocumentMetadata

from ..chunking import Chunk
from ..config import Settings
from .index import IndexedChunk, SearchFilter

SEMANTIC_CONFIGURATION = "medinexus-semantic"
VECTOR_PROFILE = "medinexus-vector"
SEPARATOR = "|"
BATCH_SIZE = 500


class AzureSearchIndex:
    def __init__(self, settings: Settings, dimensions: int):
        key = settings.search_api_key
        credential = AzureKeyCredential(key.get_secret_value()) if key else DefaultAzureCredential()
        self._name = settings.search_index_name
        self._indexes = SearchIndexClient(settings.search_endpoint, credential)
        self._indexes.create_or_update_index(index_definition(self._name, dimensions))
        self._client = SearchClient(settings.search_endpoint, self._name, credential)

    def ping(self) -> None:
        self._indexes.get_index(self._name)

    def replace_version(self, chunks: list[IndexedChunk], vectors: list[list[float]]) -> None:
        version_id = chunks[0].metadata.version_id
        documents = [
            {
                "chunk_id": item.chunk_id,
                **metadata_fields(item.metadata),
                "section": item.chunk.section,
                "page_start": item.chunk.page_start,
                "page_end": item.chunk.page_end,
                "content": item.chunk.text,
                "vector": vector,
            }
            for item, vector in zip(chunks, vectors, strict=True)
        ]
        # Write first and delete leftovers second, so that the version never disappears from search.
        self._send("upload_documents", documents)
        leftovers = self._chunk_ids(version_id) - {item.chunk_id for item in chunks}
        self._send("delete_documents", [{"chunk_id": chunk_id} for chunk_id in leftovers])

    def update_metadata(self, metadata: DocumentMetadata) -> int:
        chunk_ids = self._chunk_ids(metadata.version_id)
        fields = metadata_fields(metadata)
        self._send("merge_documents", [{"chunk_id": chunk_id, **fields} for chunk_id in chunk_ids])
        return len(chunk_ids)

    def _chunk_ids(self, version_id: str) -> set[str]:
        results = self._client.search("*", filter=f"version_id eq {quote(version_id)}", select=["chunk_id"])
        return {result["chunk_id"] for result in results}

    def _send(self, operation: str, documents: list[dict]) -> None:
        for start in range(0, len(documents), BATCH_SIZE):
            results = getattr(self._client, operation)(documents[start : start + BATCH_SIZE])
            failed = [r.key for r in results if not r.succeeded]
            if failed:
                raise RuntimeError(f"Azure AI Search refused {len(failed)} chunks, starting with {failed[0]}")

    def search(self, query: str, vector: list[float], where: SearchFilter, top_k: int) -> list[IndexedChunk]:
        results = self._client.search(
            query,
            vector_queries=[VectorizedQuery(vector=vector, k_nearest_neighbors=50, fields="vector")],
            vector_filter_mode="preFilter",
            filter=filter_expression(where),
            query_type="semantic",
            semantic_configuration_name=SEMANTIC_CONFIGURATION,
            top=top_k,
        )
        return [to_chunk(result) for result in results]


def quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def filter_expression(where: SearchFilter) -> str:
    def one_of(field: str, values) -> str:
        return f"search.in({field}, {quote(SEPARATOR.join(values))}, '{SEPARATOR}')"

    today = f"{where.on.isoformat()}T00:00:00Z"
    parts = [
        "approval_status eq 'approved'",
        f"effective_date le {today}",
        f"valid_until gt {today}",
        f"allowed_roles/any(r: {one_of('r', [role.value for role in where.roles])})",
    ]
    if where.categories:
        parts.append(one_of("category", where.categories))
    if where.departments:
        parts.append(one_of("department", where.departments))
    return " and ".join(parts)


def metadata_fields(metadata: DocumentMetadata) -> dict:
    def at(day: date | None) -> str | None:
        return f"{day.isoformat()}T00:00:00Z" if day else None

    return {
        "document_id": metadata.document_id,
        "version_id": metadata.version_id,
        "title": metadata.title,
        "category": metadata.category,
        "department": metadata.department,
        "allowed_roles": [role.value for role in metadata.allowed_roles],
        "approval_status": metadata.approval_status.value,
        "effective_date": at(metadata.effective_date),
        "valid_until": at(metadata.valid_until),
        "metadata_json": metadata.model_dump_json(),
    }


def to_chunk(result: dict) -> IndexedChunk:
    return IndexedChunk(
        chunk_id=result["chunk_id"],
        metadata=DocumentMetadata.model_validate_json(result["metadata_json"]),
        chunk=Chunk(result["content"], result["section"], result["page_start"], result["page_end"]),
        score=result.get("@search.reranker_score") or result["@search.score"],
    )


def index_definition(name: str, dimensions: int) -> SearchIndex:
    text, day, number = SearchFieldDataType.STRING, SearchFieldDataType.DATE_TIME_OFFSET, SearchFieldDataType.INT32
    return SearchIndex(
        name=name,
        fields=[
            SimpleField(name="chunk_id", type=text, key=True),
            SimpleField(name="document_id", type=text, filterable=True),
            SimpleField(name="version_id", type=text, filterable=True),
            SearchableField(name="title", type=text),
            SearchableField(name="section", type=text),
            SearchableField(name="content", type=text, analyzer_name="en.microsoft"),
            SimpleField(name="category", type=text, filterable=True, facetable=True),
            SimpleField(name="department", type=text, filterable=True, facetable=True),
            SimpleField(name="allowed_roles", type=SearchFieldDataType.Collection(text), filterable=True),
            SimpleField(name="approval_status", type=text, filterable=True),
            SimpleField(name="effective_date", type=day, filterable=True),
            SimpleField(name="valid_until", type=day, filterable=True),
            SimpleField(name="page_start", type=number),
            SimpleField(name="page_end", type=number),
            SimpleField(name="metadata_json", type=text),
            SearchField(
                name="vector",
                type=SearchFieldDataType.Collection(SearchFieldDataType.SINGLE),
                searchable=True,
                hidden=True,
                vector_search_dimensions=dimensions,
                vector_search_profile_name=VECTOR_PROFILE,
            ),
        ],
        vector_search=VectorSearch(
            algorithms=[HnswAlgorithmConfiguration(name="hnsw")],
            profiles=[VectorSearchProfile(name=VECTOR_PROFILE, algorithm_configuration_name="hnsw")],
        ),
        semantic_search=SemanticSearch(
            configurations=[
                SemanticConfiguration(
                    name=SEMANTIC_CONFIGURATION,
                    prioritized_fields=SemanticPrioritizedFields(
                        title_field=SemanticField(field_name="title"),
                        content_fields=[SemanticField(field_name="content")],
                        keywords_fields=[SemanticField(field_name="section")],
                    ),
                )
            ]
        ),
    )

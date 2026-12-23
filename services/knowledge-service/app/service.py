import logging
from datetime import UTC, date, datetime

from medinexus_shared.schemas import Event, ProcessingStatus, SearchHit, SearchRequest, SearchResponse
from medinexus_shared.security import Principal

from .adapters import Embedder, IndexedChunk, SearchFilter, SearchIndex
from .chunking import chunk_pages
from .document_client import DocumentClient

logger = logging.getLogger(__name__)


class KnowledgeService:
    def __init__(self, documents: DocumentClient, embedder: Embedder, index: SearchIndex, chunk_size: int):
        self._documents = documents
        self._embedder = embedder
        self._index = index
        self._chunk_size = chunk_size

    def on_document_processed(self, event: Event) -> None:
        """Bring the index in line with the Document Service.

        The event says only that something changed. Reading the current state makes repeated and late events harmless.
        """
        document_id, version_id = event.payload["document_id"], event.payload["version_id"]
        content = self._documents.content(document_id, version_id)
        if event.payload.get("reason") == "metadata" and self._index.update_metadata(content.metadata):
            return

        chunks = [
            IndexedChunk(chunk_id=f"{version_id}-{number:04d}", metadata=content.metadata, chunk=chunk)
            for number, chunk in enumerate(chunk_pages(content.pages, self._chunk_size), 1)
        ]
        if not chunks:
            self._documents.report(
                document_id, version_id, ProcessingStatus.FAILED, error="No usable text was found in the file."
            )
            return
        # The title and section say what a passage is about, even when its text doesn't.
        texts = [f"{c.metadata.title}\n{c.chunk.section or ''}\n{c.chunk.text}" for c in chunks]
        self._index.replace_version(chunks, self._embedder.embed(texts))
        self._documents.report(document_id, version_id, ProcessingStatus.INDEXED, chunks=len(chunks))
        logger.info("document indexed", extra={"version_id": version_id, "chunks": len(chunks)})

    def search(self, request: SearchRequest, user: Principal) -> SearchResponse:
        today = datetime.now(UTC).date()
        where = SearchFilter(
            roles=tuple(user.roles),
            on=today,
            categories=tuple(request.categories or ()),
            departments=tuple(request.departments or ()),
        )
        vector = self._embedder.embed([request.query])[0]
        results = self._index.search(request.query, vector, where, request.top_k)
        return SearchResponse(query=request.query, hits=[self._to_hit(r, today) for r in results])

    @staticmethod
    def _to_hit(item: IndexedChunk, today: date) -> SearchHit:
        data = item.metadata
        return SearchHit(
            chunk_id=item.chunk_id,
            document_id=data.document_id,
            version_id=data.version_id,
            version_number=data.version_number,
            title=data.title,
            category=data.category,
            department=data.department,
            section=item.chunk.section,
            page_start=item.chunk.page_start,
            page_end=item.chunk.page_end,
            content=item.chunk.text,
            effective_date=data.effective_date,
            review_date=data.review_date,
            review_overdue=bool(data.review_date and data.review_date < today),
            score=round(item.score, 5),
        )

from dataclasses import dataclass
from datetime import date
from typing import Protocol

from medinexus_shared.schemas import DocumentMetadata
from medinexus_shared.security import Role

from ..chunking import Chunk


@dataclass
class IndexedChunk:
    chunk_id: str
    metadata: DocumentMetadata
    chunk: Chunk
    score: float = 0.0


@dataclass(frozen=True)
class SearchFilter:
    """Conditions that every result must meet. The index applies them inside the query."""

    roles: tuple[Role, ...]
    on: date
    categories: tuple[str, ...] = ()
    departments: tuple[str, ...] = ()


class SearchIndex(Protocol):
    def replace_version(self, chunks: list[IndexedChunk], vectors: list[list[float]]) -> None: ...

    def update_metadata(self, metadata: DocumentMetadata) -> int:
        """Returns the number of chunks updated. Zero means that the version isn't indexed."""

    def search(self, query: str, vector: list[float], where: SearchFilter, top_k: int) -> list[IndexedChunk]: ...

    def ping(self) -> None: ...

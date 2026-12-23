from .embeddings import Embedder, build_embedder
from .index import IndexedChunk, SearchFilter, SearchIndex
from .local_index import LocalSearchIndex


def build_index(settings, dimensions: int) -> SearchIndex:
    if settings.search_provider == "azure":
        from .azure_index import AzureSearchIndex

        return AzureSearchIndex(settings, dimensions)
    return LocalSearchIndex(settings.local_index_path, settings.embedding_provider, dimensions)


__all__ = [
    "Embedder",
    "IndexedChunk",
    "LocalSearchIndex",
    "SearchFilter",
    "SearchIndex",
    "build_embedder",
    "build_index",
]

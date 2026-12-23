from contextlib import asynccontextmanager

from fastapi import FastAPI

from medinexus_shared.messaging import EventBus, build_event_bus
from medinexus_shared.schemas import EventType
from medinexus_shared.security import build_service_token_provider
from medinexus_shared.utilities.app import create_service_app

from .adapters import build_embedder, build_index
from .config import Settings
from .document_client import DocumentClient
from .routes import router
from .service import KnowledgeService


def create_app(
    settings: Settings | None = None, events: EventBus | None = None, documents: DocumentClient | None = None
) -> FastAPI:
    settings = settings or Settings()
    events = events or build_event_bus(settings, "knowledge-service")
    documents = documents or DocumentClient(settings.document_service_url, build_service_token_provider(settings))
    embedder = build_embedder(settings)
    index = build_index(settings, embedder.dimensions)
    knowledge = KnowledgeService(documents, embedder, index, settings.chunk_size)
    events.subscribe(EventType.DOCUMENT_PROCESSED, knowledge.on_document_processed)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        events.start()
        yield
        events.stop()
        documents.close()

    app = create_service_app(
        "knowledge-service",
        "Chunking, embeddings, indexing and permission-aware search.",
        settings,
        lifespan,
        lambda _: {"index": index.ping, "events": events.ping},
    )
    app.state.knowledge = knowledge
    app.include_router(router)
    return app

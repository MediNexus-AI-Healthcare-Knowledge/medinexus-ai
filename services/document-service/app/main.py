from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from medinexus_shared.messaging import EventBus, build_event_bus
from medinexus_shared.utilities.app import create_service_app
from medinexus_shared.utilities.database import create_session_factory

from .adapters import build_extractor, build_storage
from .config import Settings
from .routes import router
from .service import DocumentService


def create_app(settings: Settings | None = None, events: EventBus | None = None) -> FastAPI:
    settings = settings or Settings()
    events = events or build_event_bus(settings, "document-service")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        events.start()
        yield
        events.stop()
        app.state.session_factory.kw["bind"].dispose()

    def check_database(app: FastAPI):
        with app.state.session_factory() as session:
            session.execute(text("select 1"))

    storage = build_storage(settings)
    app = create_service_app(
        "document-service",
        "Uploads, text extraction, versions and approval status.",
        settings,
        lifespan,
        lambda app: {"database": lambda: check_database(app), "events": events.ping, "storage": storage.ping},
    )
    app.state.session_factory = create_session_factory(settings.database_url.get_secret_value())
    app.state.documents = DocumentService(app.state.session_factory, storage, build_extractor(settings), events)
    app.state.documents.subscribe()
    app.include_router(router)
    return app

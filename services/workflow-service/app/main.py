from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from medinexus_shared.messaging import EventBus, build_event_bus
from medinexus_shared.utilities.app import create_service_app
from medinexus_shared.utilities.database import create_session_factory

from .case_routes import authorizations_router, claims_router
from .cases import AUTHORIZATIONS, CLAIMS, CaseService
from .config import Settings
from .payer import PayerClient
from .routes import router


def create_app(
    settings: Settings | None = None, events: EventBus | None = None, payer: PayerClient | None = None
) -> FastAPI:
    settings = settings or Settings()
    events = events or build_event_bus(settings, "workflow-service")
    payer = payer or PayerClient(settings.payer_url, settings.payer_api_key)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        events.start()
        yield
        events.stop()
        payer.close()
        app.state.session_factory.kw["bind"].dispose()

    def check_database(app: FastAPI):
        with app.state.session_factory() as session:
            session.execute(text("select 1"))

    app = create_service_app(
        "workflow-service",
        "Document approvals, claims and prior authorizations.",
        settings,
        lifespan,
        lambda app: {"database": lambda: check_database(app), "events": events.ping},
    )
    app.state.session_factory = create_session_factory(settings.database_url.get_secret_value())
    app.state.events = events
    sessions = app.state.session_factory
    app.state.cases = {kind.name: CaseService(kind, sessions, payer, events) for kind in (CLAIMS, AUTHORIZATIONS)}
    for included in (router, claims_router, authorizations_router):
        app.include_router(included)
    return app

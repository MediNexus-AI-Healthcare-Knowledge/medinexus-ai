from collections.abc import Callable
from contextlib import asynccontextmanager
from functools import cache

from fastapi import FastAPI
from sqlalchemy import text

from medinexus_shared.messaging import EventBus, build_event_bus
from medinexus_shared.utilities.app import create_service_app
from medinexus_shared.utilities.database import create_session_factory

from .config import Settings
from .evaluation import EvaluationService
from .langfuse import LangfuseScores
from .recorder import AuditRecorder
from .routes import router
from .scoring import Scorer, build_scorer, ragas_installed


def create_app(
    settings: Settings | None = None, events: EventBus | None = None, scorer: Callable[[], Scorer] | None = None
) -> FastAPI:
    settings = settings or Settings()
    events = events or build_event_bus(settings, "audit-evaluation-service")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        events.start()
        yield
        events.stop()
        app.state.evaluations.close()
        app.state.session_factory.kw["bind"].dispose()

    def check_database(app: FastAPI):
        with app.state.session_factory() as session:
            session.execute(text("select 1"))

    app = create_service_app(
        "audit-evaluation-service",
        "Audit trail, knowledge gaps and the evaluation of answers.",
        settings,
        lifespan,
        lambda app: {"database": lambda: check_database(app), "events": events.ping},
    )
    app.state.session_factory = create_session_factory(settings.database_url.get_secret_value())
    AuditRecorder(app.state.session_factory).subscribe(events)
    app.state.evaluations = EvaluationService(
        app.state.session_factory,
        cache(scorer or (lambda: build_scorer(settings))),
        LangfuseScores(settings) if settings.langfuse_base_url else None,
    )
    app.state.can_evaluate = scorer is not None or ragas_installed()
    app.include_router(router)
    return app

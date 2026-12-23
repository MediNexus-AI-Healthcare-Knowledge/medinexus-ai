from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from medinexus_shared.utilities.app import create_service_app
from medinexus_shared.utilities.database import create_session_factory

from .config import Settings
from .dev_auth import DevTokenIssuer
from .routes import router


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        app.state.session_factory.kw["bind"].dispose()

    def check_database(app: FastAPI):
        with app.state.session_factory() as session:
            session.execute(text("select 1"))

    app = create_service_app(
        "identity-service",
        "Users, roles and sign-in.",
        settings,
        lifespan,
        lambda app: {"database": lambda: check_database(app)},
    )
    app.state.session_factory = create_session_factory(settings.database_url.get_secret_value())
    app.state.dev_issuer = DevTokenIssuer(settings) if settings.auth_mode == "dev" else None
    app.include_router(router)
    return app

"""The application factory that gives every service the same operational behaviour."""

import logging
from collections.abc import Callable

from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    PlatformCollector,
    ProcessCollector,
    generate_latest,
)
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException

from ..logging import configure_logging, get_correlation_id
from ..schemas.errors import ApiError, ErrorBody, ErrorResponse
from ..security.tokens import TokenVerifier
from .http import RequestContextMiddleware
from .settings import BaseServiceSettings
from .telemetry import configure_tracing

ERROR_RESPONSES = {
    401: {"model": ErrorResponse, "description": "Not signed in, or the token is not valid"},
    403: {"model": ErrorResponse, "description": "The user's role does not allow this"},
    422: {"model": ErrorResponse, "description": "The request is not valid"},
}


# FastAPI's own tracing records search text in addresses and the text of exceptions. The middleware below doesn't.
NO_TELEMETRY = {"tracing": False, "metrics": False, "logs": False, "operation_spans": False, "auto_configure": False}


def _error(status: int, code: str, message: str, details=None) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorBody(code=code, message=message, correlation_id=get_correlation_id(), details=details)
    )
    return JSONResponse(body.model_dump(exclude_none=True), status_code=status)


def create_service_app(
    name: str,
    description: str,
    settings: BaseServiceSettings,
    lifespan,
    readiness_checks: Callable[[FastAPI], dict[str, Callable[[], object]]],
) -> FastAPI:
    configure_logging(name, settings.log_level)
    configure_tracing(name, settings)
    logger = logging.getLogger(name)
    app = FastAPI(
        title=f"MediNexus AI: {name}",
        description=description,
        version="0.1.0",
        lifespan=lifespan,
        telemetry=NO_TELEMETRY,
    )
    app.state.settings = settings
    app.state.token_verifier = TokenVerifier(settings.auth_issuer, settings.auth_audience, settings.auth_jwks_url)

    registry = CollectorRegistry()
    ProcessCollector(registry=registry)
    PlatformCollector(registry=registry)
    requests = Counter("http_requests_total", "Requests", ["service", "method", "route", "status"], registry=registry)
    latency = Histogram("http_request_duration_seconds", "Latency", ["service", "method", "route"], registry=registry)
    reachable = Gauge("dependency_up", "1 if the service reaches it", ["service", "dependency"], registry=registry)
    app.state.metrics_registry = registry

    def observe(method: str, route: str, status: int, seconds: float) -> None:
        requests.labels(name, method, route, str(status)).inc()
        latency.labels(name, method, route).observe(seconds)

    def unexpected_error() -> JSONResponse:
        return _error(500, "internal_error", "Something went wrong. Quote the correlation ID if you report it.")

    app.add_middleware(RequestContextMiddleware, logger=logger, observe=observe, unexpected_error=unexpected_error)

    @app.exception_handler(ApiError)
    async def handle_api_error(_: Request, exc: ApiError):
        return _error(exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError):
        # The rejected input is left out, because it can hold personal data.
        details = [{"field": ".".join(str(p) for p in e["loc"]), "problem": e["msg"]} for e in exc.errors()]
        return _error(422, "invalid_request", "Some of the information isn't valid.", details)

    @app.exception_handler(DataError)
    async def handle_unstorable_text(_: Request, __: DataError):
        # For example a null character, which PostgreSQL can't hold.
        return _error(422, "invalid_request", "The text contains characters that can't be used.")

    @app.exception_handler(HTTPException)
    async def handle_http_error(_: Request, exc: HTTPException):
        return _error(exc.status_code, "http_error", str(exc.detail))

    @app.get("/health", tags=["operations"], summary="Is the process running?")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": name}

    @app.get("/health/ready", tags=["operations"], summary="Can the service reach what it depends on?")
    async def ready(response: Response) -> dict:
        results = await check_dependencies()
        healthy = all(value == "ok" for value in results.values())
        response.status_code = 200 if healthy else 503
        return {"status": "ok" if healthy else "unavailable", "dependencies": results}

    async def check_dependencies() -> dict[str, str]:
        results = {}
        for dependency, check in readiness_checks(app).items():
            try:
                await run_in_threadpool(check)
                results[dependency] = "ok"
            except Exception as exc:
                logger.warning("dependency not ready", extra={"dependency": dependency, "reason": type(exc).__name__})
                results[dependency] = "unavailable"
            reachable.labels(name, dependency).set(results[dependency] == "ok")
        return results

    @app.get("/metrics", tags=["operations"], include_in_schema=False)
    async def metrics() -> Response:
        await check_dependencies()
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    return app

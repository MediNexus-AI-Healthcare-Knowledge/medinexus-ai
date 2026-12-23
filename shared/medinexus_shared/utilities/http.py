import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders

from ..logging import correlation_id_var, get_correlation_id
from .telemetry import SpanKind, Status, StatusCode, span, trace_headers

CORRELATION_HEADER = "X-Correlation-ID"
QUIET = ("/health", "/health/ready", "/metrics")
TRACE_HEADERS = ("traceparent", "tracestate")
_VALID_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")


def outgoing_headers(token: str) -> dict[str, str]:
    correlation_id = get_correlation_id() or str(uuid.uuid4())
    return {"Authorization": f"Bearer {token}", CORRELATION_HEADER: correlation_id, **trace_headers()}


class RequestContextMiddleware:
    """Sets the correlation ID, then logs and measures the request.

    Written as plain ASGI so that it does not buffer streamed responses.
    """

    def __init__(self, app, logger, observe, unexpected_error):
        self.app = app
        self.unexpected_error = unexpected_error
        self.logger = logger
        self.observe = observe

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if scope["path"] in QUIET:
            return await self._handle(scope, receive, send, None)
        parent = {name: value for name, value in Headers(scope=scope).items() if name in TRACE_HEADERS}
        with span(scope["method"], SpanKind.SERVER, parent, **{"http.request.method": scope["method"]}) as current:
            await self._handle(scope, receive, send, current)

    async def _handle(self, scope, receive, send, current):
        incoming = Headers(scope=scope).get(CORRELATION_HEADER, "")
        correlation_id = incoming if _VALID_ID.fullmatch(incoming) else str(uuid.uuid4())
        reset = correlation_id_var.set(correlation_id)
        started = time.perf_counter()
        status = 500
        response_started = False

        async def send_with_header(message):
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status = message["status"]
                response_started = True
                MutableHeaders(scope=message)[CORRELATION_HEADER] = correlation_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_header)
        except Exception:
            self.logger.exception("unhandled error")
            if response_started:
                raise
            await self.unexpected_error()(scope, receive, send_with_header)
        finally:
            seconds = time.perf_counter() - started
            # The route template keeps metric labels bounded. Raw paths would not.
            route = getattr(scope.get("route"), "path", "unmatched")
            self.observe(scope["method"], route, status, seconds)
            if current:
                current.update_name(f"{scope['method']} {route}")
                current.set_attributes(
                    {"http.route": route, "http.response.status_code": status, "correlation_id": correlation_id}
                )
                if status >= 500:
                    current.set_status(Status(StatusCode.ERROR))
                self.logger.info(
                    "request",
                    extra={
                        "method": scope["method"],
                        "route": route,
                        "status": status,
                        "duration_ms": round(seconds * 1000, 1),
                    },
                )
            correlation_id_var.reset(reset)

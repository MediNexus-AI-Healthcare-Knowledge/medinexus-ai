import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders

from ..logging import correlation_id_var, get_correlation_id

CORRELATION_HEADER = "X-Correlation-ID"
_VALID_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")


def outgoing_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", CORRELATION_HEADER: get_correlation_id() or str(uuid.uuid4())}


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
            if route not in ("/health", "/health/ready", "/metrics"):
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

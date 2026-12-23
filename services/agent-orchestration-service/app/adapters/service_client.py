import logging

import httpx

from medinexus_shared.schemas import ApiError
from medinexus_shared.utilities.http import outgoing_headers

logger = logging.getLogger(__name__)


class ServiceClient:
    """Calls another MediNexus service as the signed-in user, so that service applies the user's own permissions."""

    def __init__(self, base_url: str, name: str, transport: httpx.BaseTransport | None = None):
        self._name = name
        # Only connection attempts are repeated, never a request that may have arrived.
        transport = transport or httpx.HTTPTransport(retries=2)
        self._http = httpx.Client(base_url=f"{base_url}/api/v1", timeout=30, transport=transport)

    def call(self, method: str, path: str, user_token: str, **kwargs):
        try:
            response = self._http.request(method, path, headers=outgoing_headers(user_token), **kwargs)
        except httpx.HTTPError as exc:
            raise self._unavailable(str(exc)) from exc
        if response.status_code in (401, 403, 404, 409, 422):
            error = response.json().get("error", {})
            raise ApiError(response.status_code, error.get("code", "refused"), error.get("message", "Refused."))
        if response.is_error:
            raise self._unavailable(f"status {response.status_code}")
        return response.json()

    def _unavailable(self, reason: str) -> ApiError:
        logger.error("service call failed", extra={"target": self._name, "reason": reason})
        code = f"{self._name.lower().split()[0]}_unavailable"
        return ApiError(503, code, f"{self._name} isn't available right now. Try again soon.")

    def close(self) -> None:
        self._http.close()

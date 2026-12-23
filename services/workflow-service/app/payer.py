import logging
from typing import Literal

import httpx
from pydantic import BaseModel, SecretStr

from medinexus_shared.logging import get_correlation_id
from medinexus_shared.schemas import ApiError
from medinexus_shared.utilities.http import CORRELATION_HEADER

logger = logging.getLogger(__name__)


class PayerReply(BaseModel):
    reference: str
    status: Literal["pending", "needs_information", "approved", "denied"]
    reason: str


class PayerClient:
    """Talks to the payer over HTTP. Only the mock payer exists today."""

    def __init__(self, base_url: str, api_key: SecretStr, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(base_url=f"{base_url}/payer/v1", timeout=10, transport=transport, trust_env=False)
        self._key = api_key

    def submit(self, kind: str, body: dict, idempotency_key: str) -> PayerReply:
        return self._call("POST", f"/{kind}", json=body, headers={"Idempotency-Key": idempotency_key})

    def status(self, reference: str) -> PayerReply:
        return self._call("GET", f"/requests/{reference}")

    def _call(self, method: str, path: str, headers: dict | None = None, **kwargs) -> PayerReply:
        sent = {"X-API-Key": self._key.get_secret_value(), CORRELATION_HEADER: get_correlation_id(), **(headers or {})}
        try:
            response = self._http.request(method, path, headers=sent, **kwargs)
            response.raise_for_status()
            return PayerReply.model_validate(response.json())
        except (httpx.HTTPError, ValueError) as exc:
            logger.error("payer call failed", extra={"reason": str(exc)})
            raise ApiError(503, "payer_unavailable", "The payer can't be reached. Nothing was changed.") from exc

    def close(self) -> None:
        self._http.close()

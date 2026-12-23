import logging

import httpx

from medinexus_shared.utilities.telemetry import langfuse_authorization

from .config import Settings

logger = logging.getLogger(__name__)


class LangfuseScores:
    """Adds the scores to the traces of the answers in Langfuse."""

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(
            base_url=f"{settings.langfuse_base_url.rstrip('/')}/api/public",
            headers={"Authorization": langfuse_authorization(settings)},
            timeout=15,
            transport=transport,
        )

    def send(self, trace_id: str, run_id: str, scores: dict[str, float | None]) -> None:
        for name, value in scores.items():
            if value is None:
                continue
            body = {"id": f"{run_id}-{trace_id}-{name}", "traceId": trace_id, "name": name, "value": value}
            try:
                self._http.post("/scores", json=body | {"dataType": "NUMERIC"}).raise_for_status()
            except httpx.HTTPError as exc:
                # The scores are kept in the database, so an evaluation doesn't fail over this.
                logger.warning("score not sent to Langfuse", extra={"reason": type(exc).__name__})
                return

    def close(self) -> None:
        self._http.close()

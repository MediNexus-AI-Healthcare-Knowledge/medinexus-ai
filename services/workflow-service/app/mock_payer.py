"""A pretend insurance company for demonstrations. Its rules are invented and have no real-world meaning.

It runs as its own process from the Workflow Service's image and is never deployed to production:
uvicorn --factory app.mock_payer:create_app

The outcome is part of the reference, so the mock needs no storage. A pending request is approved when asked again.
"""

import hashlib
import hmac
from datetime import UTC, date, datetime

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from medinexus_shared.logging import configure_logging

from .config import Settings
from .payer import PayerReply

FILING_LIMIT_DAYS = 90
REVIEW_AMOUNT = 5000
AUTHORIZATION_AMOUNT = 1000
MINIMUM_INFORMATION = 30

OUTCOMES = {
    "PND": ("approved", "Approved after review."),
    "INF": ("needs_information", "More information is still needed."),
    "APP": ("approved", "Approved."),
    "DEN": ("denied", "Denied."),
}


class PayerClaim(BaseModel):
    number: str
    service_code: str
    amount: float
    date_of_service: date
    authorization_number: str | None = None


class PayerAuthorization(BaseModel):
    number: str
    service_code: str
    urgent: bool
    supporting_information: str


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    if settings.environment == "production":
        raise RuntimeError("the mock payer must not run in production")
    configure_logging("mock-payer", settings.log_level)
    app = FastAPI(title="Mock payer", description=__doc__)

    def check_key(x_api_key: str = Header()) -> None:
        if not hmac.compare_digest(x_api_key.encode(), settings.payer_api_key.get_secret_value().encode()):
            raise HTTPException(401, "wrong key")

    def reply(prefix: str, status: str, reason: str, key: str) -> PayerReply:
        # The same key gives the same reference, so a repeated submission is recognized.
        digest = hashlib.sha256(key.encode()).hexdigest()[:10].upper()
        return PayerReply(reference=f"{prefix}-{digest}", status=status, reason=reason)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/payer/v1/claims", dependencies=[Depends(check_key)])
    def claim(body: PayerClaim, idempotency_key: str = Header()) -> PayerReply:
        age = (datetime.now(UTC).date() - body.date_of_service).days
        if age > FILING_LIMIT_DAYS:
            reason = f"Received {age} days after the date of service. The limit is {FILING_LIMIT_DAYS} days."
            return reply("DEN", "denied", reason, idempotency_key)
        if body.amount > AUTHORIZATION_AMOUNT and not body.authorization_number:
            reason = f"An authorization number is required above {AUTHORIZATION_AMOUNT} dollars."
            return reply("INF", "needs_information", reason, idempotency_key)
        if body.amount > REVIEW_AMOUNT:
            return reply("PND", "pending", "A payer reviewer is looking at this claim.", idempotency_key)
        return reply("APP", "approved", "The claim meets the payer's rules.", idempotency_key)

    @app.post("/payer/v1/authorizations", dependencies=[Depends(check_key)])
    def authorization(body: PayerAuthorization, idempotency_key: str = Header()) -> PayerReply:
        if len(body.supporting_information.strip()) < MINIMUM_INFORMATION:
            reason = "Describe the clinical indication and earlier treatment."
            return reply("INF", "needs_information", reason, idempotency_key)
        if body.urgent:
            return reply("APP", "approved", "Approved as an urgent request.", idempotency_key)
        return reply("PND", "pending", "A payer reviewer is looking at this request.", idempotency_key)

    @app.get("/payer/v1/requests/{reference}", dependencies=[Depends(check_key)])
    def request_status(reference: str) -> PayerReply:
        if reference[:3] not in OUTCOMES:
            raise HTTPException(404, "unknown reference")
        status, reason = OUTCOMES[reference[:3]]
        return PayerReply(reference=reference, status=status, reason=reason)

    return app

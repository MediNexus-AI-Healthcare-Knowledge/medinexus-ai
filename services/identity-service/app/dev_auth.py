"""Development sign-in. It stands in for Entra ID so the app can run without a tenant.

BaseServiceSettings refuses to start a deployed service in this mode.
"""

import json
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from medinexus_shared.security import Role
from medinexus_shared.utilities.database import utcnow

from .config import Settings
from .schemas import DevUser

KEY_ID = "medinexus-dev"

DEV_USERS = {
    user.username: user
    for user in [
        DevUser(username="nurse", display_name="Demo Nurse", role=Role.CLINICIAN, description="Doctor / nurse"),
        DevUser(
            username="researcher",
            display_name="Demo Researcher",
            role=Role.RESEARCHER,
            description="Medical researcher",
        ),
        DevUser(
            username="claims",
            display_name="Demo Claims Specialist",
            role=Role.CLAIMS_STAFF,
            description="Claims / billing staff",
        ),
        DevUser(
            username="authorization",
            display_name="Demo Authorization Coordinator",
            role=Role.AUTH_COORDINATOR,
            description="Authorization coordinator",
        ),
        DevUser(
            username="knowledge",
            display_name="Demo Knowledge Manager",
            role=Role.KNOWLEDGE_MANAGER,
            description="Knowledge manager",
        ),
        DevUser(
            username="reviewer", display_name="Demo Reviewer", role=Role.REVIEWER_ADMIN, description="Reviewer / admin"
        ),
    ]
}


class DevTokenIssuer:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._key = self._load_or_create_key(settings.dev_signing_key_path)

    @staticmethod
    def _load_or_create_key(path: Path) -> rsa.RSAPrivateKey:
        if path.exists():
            return serialization.load_pem_private_key(path.read_bytes(), password=None)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(mode=0o600)
        path.write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            )
        )
        return key

    def jwks(self) -> dict:
        public = json.loads(RSAAlgorithm.to_jwk(self._key.public_key()))
        return {"keys": [{**public, "kid": KEY_ID, "use": "sig", "alg": "RS256"}]}

    def issue(self, subject: str, name: str, roles: list[Role], email: str | None = None) -> tuple[str, int]:
        seconds = self._settings.dev_token_minutes * 60
        now = int(utcnow().timestamp())
        claims = {
            "iss": self._settings.auth_issuer,
            "aud": self._settings.auth_audience,
            "sub": subject,
            "name": name,
            "roles": [role.value for role in roles],
            "iat": now,
            "exp": now + seconds,
        }
        if email:
            claims["preferred_username"] = email
        return jwt.encode(claims, self._key, algorithm="RS256", headers={"kid": KEY_ID}), seconds

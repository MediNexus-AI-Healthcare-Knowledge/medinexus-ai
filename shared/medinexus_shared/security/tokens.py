"""Validation of access tokens. Entra ID and development tokens take the same path."""

import logging
from functools import cached_property

import jwt
from jwt import PyJWKClient, PyJWKClientConnectionError

from ..schemas.errors import ApiError
from .principal import Principal
from .roles import Role

logger = logging.getLogger(__name__)


class TokenVerifier:
    def __init__(self, issuer: str, audience: str, jwks_url: str):
        self.issuer = issuer
        self.audience = audience
        self.jwks_url = jwks_url

    @cached_property
    def _keys(self) -> PyJWKClient:
        return PyJWKClient(self.jwks_url, cache_keys=True, lifespan=3600, timeout=5)

    def signing_key(self, token: str):
        return self._keys.get_signing_key_from_jwt(token).key

    def verify(self, token: str) -> Principal:
        try:
            claims = jwt.decode(
                token,
                self.signing_key(token),
                algorithms=["RS256"],
                audience=self.audience,
                issuer=self.issuer,
                options={"require": ["exp", "iss", "aud", "sub"]},
                leeway=30,
            )
        except PyJWKClientConnectionError as exc:
            logger.error("signing keys unavailable", extra={"jwks_url": self.jwks_url})
            raise ApiError(503, "identity_unavailable", "Sign-in can't be checked right now. Try again soon.") from exc
        except jwt.PyJWTError as exc:
            logger.info("token rejected", extra={"reason": type(exc).__name__})
            raise ApiError(401, "invalid_token", "Your session is not valid. Sign in again.") from exc

        known = {role.value for role in Role}
        roles = [Role(value) for value in claims.get("roles", []) if value in known]
        return Principal(
            # Entra's oid is stable for a user across applications. sub is not.
            id=claims.get("oid") or claims["sub"],
            name=claims.get("name") or claims.get("azp") or claims["sub"],
            email=claims.get("preferred_username") or claims.get("email"),
            roles=roles,
            token=token,
        )

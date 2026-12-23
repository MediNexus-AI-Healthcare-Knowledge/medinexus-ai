import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from medinexus_shared.schemas import ApiError
from medinexus_shared.security import Role, TokenVerifier

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class Verifier(TokenVerifier):
    def signing_key(self, token):
        return KEY.public_key()


@pytest.fixture
def verifier():
    return Verifier("issuer", "audience", "http://unused")


def token(key=KEY, algorithm="RS256", **changes):
    claims = {"iss": "issuer", "aud": "audience", "sub": "s", "exp": time.time() + 60, "roles": ["clinician"]}
    claims = {k: v for k, v in (claims | changes).items() if v is not None}
    return jwt.encode(claims, key, algorithm=algorithm)


def test_valid_token(verifier):
    principal = verifier.verify(token(oid="user-1", name="Ana", roles=["clinician", "unknown-role"]))
    assert principal.id == "user-1"
    assert principal.roles == [Role.CLINICIAN]
    assert "token" not in principal.model_dump()
    assert principal.token not in repr(principal)


@pytest.mark.parametrize(
    "bad",
    [
        {"exp": time.time() - 3600},
        {"aud": "another-api"},
        {"iss": "another-issuer"},
        {"exp": None},
        {"key": OTHER_KEY},
        {"key": "a-shared-secret-that-is-long-enough-for-hs256", "algorithm": "HS256"},
        {"key": None, "algorithm": "none"},
    ],
    ids=["expired", "audience", "issuer", "no-expiry", "wrong-key", "hs256", "unsigned"],
)
def test_bad_tokens_are_refused(verifier, bad):
    with pytest.raises(ApiError) as error:
        verifier.verify(token(**bad))
    assert error.value.status_code == 401

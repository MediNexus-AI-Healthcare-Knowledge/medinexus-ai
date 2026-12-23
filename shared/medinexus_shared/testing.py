"""Helpers for unit tests. Not used by running services."""

from fastapi import FastAPI

from .schemas.errors import ApiError
from .security.principal import Principal
from .security.roles import Role


class FakeTokenVerifier:
    """Reads a token of the form 'user-id:role,role'. Real token checks have their own tests."""

    def verify(self, token: str) -> Principal:
        user_id, _, roles = token.partition(":")
        if not roles:
            raise ApiError(401, "invalid_token", "Your session is not valid. Sign in again.")
        return Principal(id=user_id, name=user_id, roles=[Role(r) for r in roles.split(",")], token=token)


def install_fake_auth(app: FastAPI) -> None:
    app.state.token_verifier = FakeTokenVerifier()


def as_user(user_id: str, *roles: Role) -> dict[str, str]:
    return {"Authorization": f"Bearer {user_id}:{','.join(roles)}"}

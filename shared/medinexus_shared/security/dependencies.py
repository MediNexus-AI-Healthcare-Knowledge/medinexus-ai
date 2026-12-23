from collections.abc import Callable

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..schemas.errors import ApiError
from .principal import Principal
from .roles import Role

bearer = HTTPBearer(auto_error=False, description="Entra ID or development access token")


def current_principal(
    request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)
) -> Principal:
    if credentials is None:
        raise ApiError(401, "not_authenticated", "Sign in to continue.")
    principal = request.app.state.token_verifier.verify(credentials.credentials)
    if not principal.roles:
        raise ApiError(403, "no_role", "Your account has no MediNexus role. Ask an administrator for access.")
    return principal


def require_roles(*roles: Role) -> Callable[..., Principal]:
    def dependency(principal: Principal = Depends(current_principal)) -> Principal:
        if not principal.has_any(*roles):
            raise ApiError(403, "forbidden", "Your role doesn't allow this action.")
        return principal

    dependency.roles = roles  # Read by scripts/make_api_docs.py
    return dependency

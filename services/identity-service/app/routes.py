import hmac

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from medinexus_shared.schemas import ApiError
from medinexus_shared.security import Principal, Role, current_principal, require_roles
from medinexus_shared.utilities.app import ERROR_RESPONSES
from medinexus_shared.utilities.database import get_session, utcnow

from .dev_auth import DEV_USERS, DevTokenIssuer
from .models import User
from .schemas import AuthConfig, DevLoginRequest, ServiceTokenRequest, TokenResponse, UserProfile

router = APIRouter(prefix="/api/v1")


def dev_issuer(request: Request) -> DevTokenIssuer:
    issuer = request.app.state.dev_issuer
    if issuer is None:
        raise ApiError(404, "not_found", "Development sign-in is turned off.")
    return issuer


@router.get("/auth/config", tags=["auth"], summary="How the frontend should sign users in")
def auth_config(request: Request) -> AuthConfig:
    settings = request.app.state.settings
    if settings.auth_mode == "dev":
        return AuthConfig(mode="dev", dev_users=list(DEV_USERS.values()))
    return AuthConfig(
        mode="entra",
        tenant_id=settings.entra_tenant_id,
        client_id=settings.entra_client_id,
        api_scope=settings.entra_api_scope,
    )


@router.get("/auth/jwks", tags=["auth"], summary="Public signing keys (development sign-in only)")
def jwks(issuer: DevTokenIssuer = Depends(dev_issuer)) -> dict:
    return issuer.jwks()


@router.post("/auth/dev-login", tags=["auth"], summary="Sign in as a demo user (development sign-in only)")
def dev_login(body: DevLoginRequest, issuer: DevTokenIssuer = Depends(dev_issuer)) -> TokenResponse:
    user = DEV_USERS.get(body.username)
    if user is None:
        raise ApiError(401, "unknown_user", "There is no demo user with that name.")
    token, seconds = issuer.issue(
        f"dev-{user.username}", user.display_name, [user.role], f"{user.username}@medinexus.example"
    )
    return TokenResponse(access_token=token, expires_in=seconds)


@router.post("/auth/service-token", tags=["auth"], summary="Token for a service (development sign-in only)")
def service_token(
    body: ServiceTokenRequest, request: Request, issuer: DevTokenIssuer = Depends(dev_issuer)
) -> TokenResponse:
    settings = request.app.state.settings
    expected = settings.service_client_secret.get_secret_value()
    valid = bool(expected) and hmac.compare_digest(body.client_secret.encode(), expected.encode())
    if not valid:
        raise ApiError(401, "invalid_client", "The service credentials are not valid.")
    token, seconds = issuer.issue(f"service-{body.client_id}", body.client_id, [Role.SERVICE])
    return TokenResponse(access_token=token, expires_in=seconds)


@router.get("/users/me", tags=["users"], summary="The signed-in user", responses=ERROR_RESPONSES)
def me(principal: Principal = Depends(current_principal), session: Session = Depends(get_session)) -> UserProfile:
    """Creates the user record on first sign-in, and keeps it in step with the token after that."""
    user = session.scalar(select(User).where(User.subject == principal.id))
    if user is None:
        user = User(subject=principal.id)
        session.add(user)
    user.display_name = principal.name
    user.email = principal.email
    user.roles = [role.value for role in principal.roles]
    user.last_seen_at = utcnow()
    try:
        session.commit()
    except IntegrityError:
        # Two first requests arrived together. The other one created the record.
        session.rollback()
        user = session.scalars(select(User).where(User.subject == principal.id)).one()
    return UserProfile.model_validate(user)


@router.get("/users", tags=["users"], summary="People who have signed in", responses=ERROR_RESPONSES)
def list_users(
    _: Principal = Depends(require_roles(Role.REVIEWER_ADMIN)), session: Session = Depends(get_session)
) -> list[UserProfile]:
    users = session.scalars(select(User).order_by(User.display_name).limit(500))
    return [UserProfile.model_validate(user) for user in users]

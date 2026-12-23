from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from medinexus_shared.security import Role


class DevUser(BaseModel):
    username: str
    display_name: str
    role: Role
    description: str


class AuthConfig(BaseModel):
    mode: Literal["dev", "entra"]
    tenant_id: str | None = None
    client_id: str | None = None
    api_scope: str | None = None
    dev_users: list[DevUser] = []


class DevLoginRequest(BaseModel):
    username: str


class ServiceTokenRequest(BaseModel):
    client_id: str
    client_secret: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int


class UserProfile(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    subject: str
    display_name: str
    email: str | None
    roles: list[Role]
    last_seen_at: datetime

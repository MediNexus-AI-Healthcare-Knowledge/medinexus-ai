from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class BaseServiceSettings(BaseSettings):
    """Settings every service has. Each service extends this and reads its own .env file."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    environment: Literal["local", "test", "staging", "production"] = "local"
    log_level: str = "INFO"

    auth_mode: Literal["dev", "entra"] = "dev"
    auth_issuer: str = "medinexus-dev-issuer"
    auth_audience: str = "api://medinexus"
    auth_jwks_url: str = "http://localhost:8001/api/v1/auth/jwks"

    identity_service_url: str = "http://localhost:8001"
    service_client_id: str = ""
    service_client_secret: SecretStr = SecretStr("")
    service_token_audience: str | None = None

    event_bus: Literal["redis", "servicebus", "memory"] = "redis"
    redis_url: SecretStr = SecretStr("redis://localhost:6379/0")
    servicebus_namespace: str | None = None

    @model_validator(mode="after")
    def refuse_development_settings_when_deployed(self):
        if self.environment in ("staging", "production"):
            if self.auth_mode == "dev":
                raise ValueError("AUTH_MODE=dev is for local use only. Set AUTH_MODE=entra.")
            if self.event_bus != "servicebus":
                raise ValueError("EVENT_BUS must be 'servicebus' when deployed.")
        return self

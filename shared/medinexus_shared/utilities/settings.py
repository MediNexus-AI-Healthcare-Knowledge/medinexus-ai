from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .key_vault import KeyVaultSource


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
    # Only for development. When deployed, the namespace and a managed identity are used.
    servicebus_connection_string: SecretStr | None = None

    # Azure Key Vault. Empty means that secrets come from the environment.
    key_vault_url: str | None = None
    key_vault_prefix: str | None = None

    # OpenTelemetry. The address of a collector, for example http://otel-collector:4318
    otel_exporter_otlp_endpoint: str | None = None

    # Langfuse. Used by the services that run or score the agents.
    langfuse_base_url: str | None = None
    langfuse_public_key: str = ""
    langfuse_secret_key: SecretStr = SecretStr("")

    @classmethod
    def settings_customise_sources(
        cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings
    ):
        given = (init_settings, env_settings, dotenv_settings)
        return (*given, KeyVaultSource(settings_cls, *given))

    @model_validator(mode="after")
    def refuse_development_settings_when_deployed(self):
        if self.environment in ("staging", "production"):
            if self.auth_mode == "dev":
                raise ValueError("AUTH_MODE=dev is for local use only. Set AUTH_MODE=entra.")
            if self.event_bus != "servicebus":
                raise ValueError("EVENT_BUS must be 'servicebus' when deployed.")
            database = getattr(self, "database_url", None)
            if database and not database.get_secret_value().startswith("postgresql"):
                raise ValueError("DATABASE_URL must be a PostgreSQL address when deployed.")
        return self

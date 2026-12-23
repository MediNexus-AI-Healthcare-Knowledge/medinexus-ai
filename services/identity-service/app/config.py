from pathlib import Path

from pydantic import SecretStr, model_validator

from medinexus_shared.utilities.settings import BaseServiceSettings


class Settings(BaseServiceSettings):
    database_url: SecretStr = SecretStr("sqlite://")

    # Development sign-in only.
    dev_signing_key_path: Path = Path("data/dev-signing-key.pem")
    dev_token_minutes: int = 480

    # Entra ID values that the frontend needs. They are not secrets.
    entra_tenant_id: str | None = None
    entra_client_id: str | None = None
    entra_api_scope: str | None = None

    @model_validator(mode="after")
    def _entra_is_complete(self):
        if self.auth_mode == "entra" and not (self.entra_tenant_id and self.entra_client_id and self.entra_api_scope):
            raise ValueError("AUTH_MODE=entra needs ENTRA_TENANT_ID, ENTRA_CLIENT_ID and ENTRA_API_SCOPE.")
        return self

from typing import Literal

from pydantic import SecretStr, model_validator

from medinexus_shared.utilities.settings import BaseServiceSettings


class Settings(BaseServiceSettings):
    database_url: SecretStr = SecretStr("sqlite://")
    max_upload_mb: int = 20

    storage_provider: Literal["azure", "folder"] = "folder"
    storage_folder: str = "data/files"
    storage_container: str = "documents"
    # Azure: set the account URL and use a managed identity. Azurite: set the connection string.
    storage_account_url: str | None = None
    storage_connection_string: SecretStr | None = None

    extraction_provider: Literal["azure", "local"] = "local"
    document_intelligence_endpoint: str | None = None
    # Leave empty to use a managed identity.
    document_intelligence_key: SecretStr | None = None

    @model_validator(mode="after")
    def check_providers(self):
        if self.storage_provider == "azure" and not (self.storage_account_url or self.storage_connection_string):
            raise ValueError("STORAGE_PROVIDER=azure needs STORAGE_ACCOUNT_URL or STORAGE_CONNECTION_STRING")
        if self.extraction_provider == "azure" and not self.document_intelligence_endpoint:
            raise ValueError("EXTRACTION_PROVIDER=azure needs DOCUMENT_INTELLIGENCE_ENDPOINT")
        return self

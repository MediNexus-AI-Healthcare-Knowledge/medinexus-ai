from typing import Literal

from pydantic import SecretStr, model_validator

from medinexus_shared.utilities.settings import BaseServiceSettings


class Settings(BaseServiceSettings):
    document_service_url: str = "http://localhost:8004"

    chunk_size: int = 1000

    embedding_provider: Literal["azure", "openai_compatible", "hashing"] = "hashing"
    # Azure: https://<resource>.openai.azure.com/openai/v1/   Ollama: http://localhost:11434/v1
    embedding_base_url: str | None = None
    # Azure: leave empty to use a managed identity.
    embedding_api_key: SecretStr | None = None
    # Azure: the deployment name.
    embedding_model: str = "text-embedding-3-large"
    embedding_dimensions: int = 1024

    search_provider: Literal["azure", "local"] = "local"
    local_index_path: str = "data/index.db"
    search_endpoint: str | None = None
    search_api_key: SecretStr | None = None
    search_index_name: str = "medinexus-knowledge"

    @model_validator(mode="after")
    def check_providers(self):
        if self.embedding_provider != "hashing" and not self.embedding_base_url:
            raise ValueError("EMBEDDING_BASE_URL is required unless EMBEDDING_PROVIDER=hashing")
        if self.search_provider == "azure" and not self.search_endpoint:
            raise ValueError("SEARCH_PROVIDER=azure needs SEARCH_ENDPOINT")
        return self

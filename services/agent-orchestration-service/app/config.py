from typing import Literal

from pydantic import SecretStr, model_validator

from medinexus_shared.utilities.settings import BaseServiceSettings


class Settings(BaseServiceSettings):
    database_url: SecretStr = SecretStr("sqlite://")
    knowledge_service_url: str = "http://localhost:8003"
    document_service_url: str = "http://localhost:8004"
    workflow_service_url: str = "http://localhost:8005"

    pubmed_url: str = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
    # Optional. NCBI allows more requests per second with a key.
    pubmed_api_key: SecretStr | None = None
    pubmed_max_results: int = 5

    llm_provider: Literal["azure", "openai_compatible", "extractive"] = "extractive"
    # Azure: https://<resource>.openai.azure.com/openai/v1/   Ollama: http://localhost:11434/v1
    llm_base_url: str | None = None
    # Azure: leave empty to use a managed identity.
    llm_api_key: SecretStr | None = None
    # Azure: the deployment name.
    llm_model: str = ""
    llm_timeout_seconds: float = 90

    content_safety_provider: Literal["azure", "rules"] = "rules"
    content_safety_endpoint: str | None = None
    content_safety_key: SecretStr | None = None
    content_safety_block_severity: int = 4

    # Sends questions and answers to Langfuse, with common identifiers masked. Off sends only names and numbers.
    langfuse_capture_content: bool = False

    retrieval_top_k: int = 6
    max_draft_attempts: int = 2
    requests_per_minute: int = 20

    @model_validator(mode="after")
    def check_providers(self):
        if self.llm_provider != "extractive" and not (self.llm_base_url and self.llm_model):
            raise ValueError("LLM_BASE_URL and LLM_MODEL are required unless LLM_PROVIDER=extractive")
        if self.content_safety_provider == "azure" and not self.content_safety_endpoint:
            raise ValueError("CONTENT_SAFETY_PROVIDER=azure needs CONTENT_SAFETY_ENDPOINT")
        uses_azure = self.llm_provider == "azure" and self.content_safety_provider == "azure"
        if self.environment in ("staging", "production") and not uses_azure:
            raise ValueError("Deployed environments need the Azure LLM and Azure AI Content Safety.")
        return self

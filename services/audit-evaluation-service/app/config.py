from typing import Literal

from pydantic import SecretStr, model_validator

from medinexus_shared.utilities.settings import BaseServiceSettings


class Settings(BaseServiceSettings):
    database_url: SecretStr = SecretStr("sqlite://")

    # The language model that judges answers in an evaluation.
    judge_provider: Literal["azure", "openai_compatible", "none"] = "none"
    judge_base_url: str | None = None
    # Azure: leave empty to use a managed identity.
    judge_api_key: SecretStr | None = None
    # Azure: the deployment names.
    judge_model: str = ""
    judge_embedding_model: str = ""

    @model_validator(mode="after")
    def check_judge(self):
        if self.judge_provider != "none" and not (self.judge_base_url and self.judge_model):
            raise ValueError("JUDGE_BASE_URL and JUDGE_MODEL are required unless JUDGE_PROVIDER=none")
        return self

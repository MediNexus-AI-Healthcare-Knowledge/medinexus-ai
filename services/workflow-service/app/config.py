from pydantic import SecretStr

from medinexus_shared.utilities.settings import BaseServiceSettings


class Settings(BaseServiceSettings):
    database_url: SecretStr = SecretStr("sqlite://")

    payer_url: str = "http://localhost:8010"
    payer_api_key: SecretStr = SecretStr("")

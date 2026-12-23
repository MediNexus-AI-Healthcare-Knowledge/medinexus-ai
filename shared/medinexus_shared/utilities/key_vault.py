"""Reads secrets from Azure Key Vault when the service starts.

Only settings that hold a secret are read. DATABASE_URL of the workflow service is the Key Vault secret
"workflow-service-database-url". A value that is set in the environment wins.
"""

from typing import Any

from pydantic import SecretStr
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource


class KeyVaultSource(PydanticBaseSettingsSource):
    def __init__(self, settings_type: type[BaseSettings], *others: PydanticBaseSettingsSource):
        super().__init__(settings_type)
        self._others = others

    def get_field_value(self, field, field_name: str) -> tuple[Any, str, bool]:
        return None, field_name, False  # Unused, because __call__ reads everything together.

    def __call__(self) -> dict[str, Any]:
        known: dict[str, Any] = {}
        for source in reversed(self._others):
            known |= source()
        url, prefix = known.get("key_vault_url"), known.get("key_vault_prefix")
        if not url:
            return {}
        if not prefix:
            raise ValueError("KEY_VAULT_PREFIX is required with KEY_VAULT_URL, for example 'workflow-service'")
        wanted = [
            name
            for name, field in self.settings_cls.model_fields.items()
            if field.annotation in (SecretStr, SecretStr | None) and name not in known
        ]
        return read_secrets(url, {name: f"{prefix}-{name.replace('_', '-')}" for name in wanted})


def read_secrets(url: str, names: dict[str, str]) -> dict[str, str]:
    from azure.core.exceptions import ResourceNotFoundError
    from azure.identity import DefaultAzureCredential
    from azure.keyvault.secrets import SecretClient

    found = {}
    with SecretClient(url, DefaultAzureCredential()) as client:
        for setting, secret in names.items():
            try:
                found[setting] = client.get_secret(secret).value
            except ResourceNotFoundError:
                continue  # Optional secrets need not exist. Required ones are checked by the settings themselves.
    return found

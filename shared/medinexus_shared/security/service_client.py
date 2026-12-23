"""Tokens that a service uses to call another service as itself, not on behalf of a user."""

import threading
import time
from typing import Protocol

import httpx

from ..utilities.settings import BaseServiceSettings


class ServiceTokenProvider(Protocol):
    def token(self) -> str: ...


class DevServiceTokenProvider:
    def __init__(self, identity_url: str, client_id: str, client_secret: str):
        self._url = f"{identity_url}/api/v1/auth/service-token"
        self._body = {"client_id": client_id, "client_secret": client_secret}
        self._lock = threading.Lock()
        self._token = ""
        self._expires = 0.0

    def token(self) -> str:
        with self._lock:
            if time.monotonic() >= self._expires:
                response = httpx.post(self._url, json=self._body, timeout=10, trust_env=False)
                response.raise_for_status()
                body = response.json()
                self._token = body["access_token"]
                self._expires = time.monotonic() + body["expires_in"] - 60
            return self._token


class EntraServiceTokenProvider:
    """Uses the managed identity of the pod. azure-identity caches the token."""

    def __init__(self, audience: str):
        from azure.identity import DefaultAzureCredential

        self._credential = DefaultAzureCredential()
        self._scope = f"{audience}/.default"

    def token(self) -> str:
        return self._credential.get_token(self._scope).token


def build_service_token_provider(settings: BaseServiceSettings) -> ServiceTokenProvider:
    if settings.auth_mode == "entra":
        return EntraServiceTokenProvider(settings.service_token_audience or settings.auth_audience)
    return DevServiceTokenProvider(
        settings.identity_service_url, settings.service_client_id, settings.service_client_secret.get_secret_value()
    )

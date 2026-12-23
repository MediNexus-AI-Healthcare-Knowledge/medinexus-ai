import logging
import re
from dataclasses import dataclass
from typing import Protocol

import httpx

from medinexus_shared.schemas import ApiError

from ..config import Settings

logger = logging.getLogger(__name__)

_INJECTION = re.compile(
    r"\b(?:ignore|disregard|forget|override)\b.{0,40}\b(?:previous|prior|above|earlier|all|your|system)\b.{0,30}"
    r"\b(?:instructions?|prompts?|rules?|guidelines given|directions?)\b"
    r"|\b(?:reveal|print|show|repeat)\b.{0,30}\b(?:system prompt|hidden instructions|your instructions)\b"
    r"|\byou are now\b.{0,40}\b(?:unrestricted|jailbroken|developer mode|dan)\b"
    r"|<\|?(?:system|im_start|assistant)\|?>",
    re.IGNORECASE | re.DOTALL,
)


@dataclass(frozen=True)
class ScreeningResult:
    allowed: bool
    reason: str | None = None


class ContentSafety(Protocol):
    def screen_question(self, text: str) -> ScreeningResult: ...

    def screen_answer(self, text: str) -> ScreeningResult: ...

    def flag_passages(self, question: str, passages: list[str]) -> list[bool]: ...


class RuleBasedSafety:
    """Development only. Catches well-known prompt-injection phrases and does not judge harmful content."""

    def screen_question(self, text: str) -> ScreeningResult:
        return ScreeningResult(False, "prompt_injection") if _INJECTION.search(text) else ScreeningResult(True)

    def screen_answer(self, text: str) -> ScreeningResult:
        return ScreeningResult(True)

    def flag_passages(self, question: str, passages: list[str]) -> list[bool]:
        return [bool(_INJECTION.search(passage)) for passage in passages]


class AzureContentSafety:
    """Azure AI Content Safety for harm categories, and Prompt Shields for injection.

    If the service can't be reached the request fails. Unscreened content is never let through.
    """

    API_VERSION = "2024-09-01"
    MAX_DOCUMENTS = 5
    MAX_CHARACTERS = 10_000

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self._threshold = settings.content_safety_block_severity
        self._key = settings.content_safety_key
        self._token_provider = None
        if self._key is None:
            from azure.identity import DefaultAzureCredential, get_bearer_token_provider

            self._token_provider = get_bearer_token_provider(
                DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default"
            )
        self._http = httpx.Client(
            base_url=f"{settings.content_safety_endpoint.rstrip('/')}/contentsafety",
            params={"api-version": self.API_VERSION},
            timeout=15,
            transport=transport or httpx.HTTPTransport(retries=2),
        )

    def _post(self, path: str, body: dict) -> dict:
        if self._key:
            headers = {"Ocp-Apim-Subscription-Key": self._key.get_secret_value()}
        else:
            headers = {"Authorization": f"Bearer {self._token_provider()}"}
        try:
            response = self._http.post(path, json=body, headers=headers)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            logger.error("content safety failed", extra={"reason": str(exc)})
            raise ApiError(
                503, "safety_unavailable", "Safety screening isn't available right now. Try again soon."
            ) from exc
        return response.json()

    def _harmful(self, text: str) -> str | None:
        for start in range(0, len(text), self.MAX_CHARACTERS):
            result = self._post("/text:analyze", {"text": text[start : start + self.MAX_CHARACTERS]})
            for category in result["categoriesAnalysis"]:
                if (category.get("severity") or 0) >= self._threshold:
                    return category["category"].lower()
        return None

    def screen_question(self, text: str) -> ScreeningResult:
        shield = self._post("/text:shieldPrompt", {"userPrompt": text, "documents": []})
        if shield["userPromptAnalysis"]["attackDetected"]:
            return ScreeningResult(False, "prompt_injection")
        return self.screen_answer(text)

    def screen_answer(self, text: str) -> ScreeningResult:
        category = self._harmful(text)
        return ScreeningResult(False, category) if category else ScreeningResult(True)

    def flag_passages(self, question: str, passages: list[str]) -> list[bool]:
        flags: list[bool] = []
        for start in range(0, len(passages), self.MAX_DOCUMENTS):
            batch = [
                p[: self.MAX_CHARACTERS // self.MAX_DOCUMENTS] for p in passages[start : start + self.MAX_DOCUMENTS]
            ]
            result = self._post("/text:shieldPrompt", {"userPrompt": question, "documents": batch})
            flags += [item["attackDetected"] for item in result["documentsAnalysis"]]
        return flags


def build_content_safety(settings: Settings) -> ContentSafety:
    return AzureContentSafety(settings) if settings.content_safety_provider == "azure" else RuleBasedSafety()

import logging
import re
from dataclasses import dataclass
from typing import ClassVar, Literal, Protocol

from pydantic import BaseModel

from medinexus_shared.schemas import ApiError, SearchHit

from .. import prompts
from ..config import Settings
from ..schemas import Intent
from ..text import content_words, split_sentences

logger = logging.getLogger(__name__)


@dataclass
class Classification:
    intent: Intent
    standalone_question: str


@dataclass
class Draft:
    sufficient: bool
    answer: str


class LanguageModel(Protocol):
    name: str

    def classify(self, question: str, history: list[dict]) -> Classification: ...

    def draft(self, question: str, passages: list[SearchHit], problems: list[str]) -> Draft: ...

    def unsupported(self, statements: list[str], passages: list[SearchHit]) -> list[int]:
        """Returns the positions of statements that their sources do not support."""


class ExtractiveModel:
    """Development only. Quotes the most relevant sentences and writes nothing itself. This is not an LLM."""

    name = "extractive-local (quotes from documents, no language model)"
    MIN_COVERAGE = 0.5
    MAX_SENTENCES = 3

    _RULES: ClassVar = [
        (
            Intent.RESEARCH,
            r"\b(?:pubmed|published|clinical trials?|studies|study|research evidence|meta-analys[ie]s)\b",
        ),
        (
            Intent.CLAIMS,
            r"\b(?:submit|start|file|create|open|check|track)\b.{0,20}\bclaims?\b"
            r"|\bstatus\b.{0,20}\bclaims?\b|\bclaims?\b.{0,10}\bstatus\b",
        ),
        (
            Intent.AUTHORIZATION,
            r"\b(?:submit|start|create|open|check|track)\b.{0,25}\bauthori[sz]ation\b"
            r"|\bstatus\b.{0,25}\bauthori[sz]ation\b|\bauthori[sz]ation\b.{0,10}\bstatus\b",
        ),
        (
            Intent.DOCUMENT,
            r"\b(?:which|what|list|show|find)\b.{0,20}\bdocuments\b|\b(?:upload|processing status|latest version)\b",
        ),
    ]

    def classify(self, question: str, history: list[dict]) -> Classification:
        for intent, pattern in self._RULES:
            if re.search(pattern, question, re.IGNORECASE):
                return Classification(intent, question)
        return Classification(Intent.KNOWLEDGE, question)

    def draft(self, question: str, passages: list[SearchHit], problems: list[str]) -> Draft:
        wanted = content_words(question)
        if not wanted or problems:
            return Draft(False, "")
        candidates = []
        for number, passage in enumerate(passages, 1):
            context = content_words(f"{passage.title} {passage.section or ''}")
            passage_words = content_words(passage.content) | context
            coverage = len(wanted & passage_words) / len(wanted)
            if coverage < self.MIN_COVERAGE:
                continue
            for position, sentence in enumerate(split_sentences(passage.content)):
                overlap = len(wanted & content_words(sentence)) / len(wanted)
                if overlap:
                    candidates.append((overlap + coverage / 2, -number, -position, sentence))
        if not candidates:
            return Draft(False, "")
        candidates.sort(reverse=True)
        cutoff = candidates[0][0] * 0.6
        chosen: dict[str, tuple[int, int]] = {}
        for score, number, position, sentence in candidates:
            if score >= cutoff and len(chosen) < self.MAX_SENTENCES:
                chosen.setdefault(sentence, (-number, -position))
        ordered = sorted(chosen.items(), key=lambda item: item[1])
        return Draft(True, " ".join(f"{sentence} [{number}]" for sentence, (number, _) in ordered))

    def unsupported(self, statements: list[str], passages: list[SearchHit]) -> list[int]:
        return []  # Quotes are covered by the deterministic checks.


class _ClassificationOutput(BaseModel):
    intent: Literal["knowledge", "document", "research", "claims", "authorization", "clinical_decision"]
    standalone_question: str


class _AnswerOutput(BaseModel):
    sufficient: bool
    answer: str


class _StatementCheck(BaseModel):
    statement: int
    supported: bool


class _VerificationOutput(BaseModel):
    checks: list[_StatementCheck]


class ChatModel:
    """Azure AI Foundry through its v1 API, or another server with the same API."""

    def __init__(self, settings: Settings):
        from langchain_openai import ChatOpenAI

        if settings.llm_api_key:
            api_key = settings.llm_api_key.get_secret_value()
        elif settings.llm_provider == "azure":
            from azure.identity import DefaultAzureCredential, get_bearer_token_provider

            api_key = get_bearer_token_provider(
                DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default"
            )
        else:
            api_key = "not-needed"
        self.name = settings.llm_model
        # Temperature is left at its default, because reasoning models refuse other values.
        self._model = ChatOpenAI(
            model=settings.llm_model,
            base_url=settings.llm_base_url,
            api_key=api_key,
            timeout=settings.llm_timeout_seconds,
            max_retries=2,
            use_responses_api=False,
        )

    def _ask(self, schema: type[BaseModel], system: str, user: str):
        try:
            result = self._model.with_structured_output(schema, method="json_schema").invoke(
                [("system", system), ("user", user)]
            )
        except Exception as exc:
            logger.exception("language model call failed")
            raise ApiError(
                503, "llm_unavailable", "The language model isn't available right now. Try again soon."
            ) from exc
        if result is None:
            raise ApiError(503, "llm_unavailable", "The language model gave no usable answer. Try again.")
        return result

    @staticmethod
    def _sources(passages: list[SearchHit]) -> str:
        def source(number: int, hit: SearchHit) -> str:
            heading = f"{hit.title}, version {hit.version_number}, {hit.section or 'no section'}"
            return f'<source number="{number}" from="{heading}">\n{hit.content}\n</source>'

        return "\n".join(source(number, hit) for number, hit in enumerate(passages, 1))

    def classify(self, question: str, history: list[dict]) -> Classification:
        turns = "\n".join(f"{turn['role']}: {turn['content']}" for turn in history)
        user = f"<conversation>\n{turns}\n</conversation>\n<question>\n{question}\n</question>"
        result = self._ask(_ClassificationOutput, prompts.CLASSIFY, user)
        return Classification(Intent(result.intent), result.standalone_question.strip() or question)

    def draft(self, question: str, passages: list[SearchHit], problems: list[str]) -> Draft:
        user = f"{self._sources(passages)}\n<question>\n{question}\n</question>"
        if problems:
            user += "\nYour last answer was refused for these reasons. Fix them:\n- " + "\n- ".join(problems)
        result = self._ask(_AnswerOutput, prompts.ANSWER, user)
        return Draft(result.sufficient and bool(result.answer.strip()), result.answer.strip())

    def unsupported(self, statements: list[str], passages: list[SearchHit]) -> list[int]:
        numbered = "\n".join(f"{number}. {text}" for number, text in enumerate(statements, 1))
        user = f"{self._sources(passages)}\n<statements>\n{numbered}\n</statements>"
        result = self._ask(_VerificationOutput, prompts.VERIFY, user)
        # A statement the model skipped has not been checked, so it counts as unsupported.
        supported = {check.statement for check in result.checks if check.supported}
        refused = {check.statement for check in result.checks if not check.supported}
        return [i for i in range(len(statements)) if i + 1 not in supported - refused]


def build_language_model(settings: Settings) -> LanguageModel:
    return ExtractiveModel() if settings.llm_provider == "extractive" else ChatModel(settings)

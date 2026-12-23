import logging
import re
from dataclasses import dataclass
from typing import ClassVar, Literal, Protocol

from pydantic import BaseModel

from medinexus_shared.logging import mask_identifiers
from medinexus_shared.schemas import ApiError, SearchHit
from medinexus_shared.utilities.telemetry import span

from .. import prompts
from ..config import Settings
from ..schemas import Intent
from ..text import REQUEST_WORDS, content_words, split_sentences
from .workflow_client import CasePath

logger = logging.getLogger(__name__)


@dataclass
class Classification:
    intent: Intent
    standalone_question: str


@dataclass
class Draft:
    sufficient: bool
    answer: str
    sources_disagree: bool = False


class CaseRequest(BaseModel):
    """What the user asked for. Required and valid values are checked later, by the agent and the Workflow Service."""

    action: Literal["start", "track"]
    number: str | None = None
    fields: dict = {}


class LanguageModel(Protocol):
    name: str

    def read_case(self, path: CasePath, question: str) -> CaseRequest: ...

    def classify(self, question: str, history: list[dict]) -> Classification: ...

    def draft(self, question: str, passages: list[SearchHit], problems: list[str]) -> Draft: ...

    def unsupported(self, statements: list[str], passages: list[SearchHit]) -> list[int]:
        """Returns the positions of statements that their sources do not support."""


class ExtractiveModel:
    """Development only. Quotes the most relevant sentences and writes nothing itself. This is not an LLM."""

    name = "extractive-local (quotes from documents, no language model)"
    MIN_COVERAGE = 0.6
    MAX_SENTENCES = 3

    _RULES_QUESTION = r"\s*(?:how|when|what|who|where|why|which|is|are|do|does|must|can|should)\b(?!.*\b(?:CLM|PA)-\d)"
    _RULES: ClassVar = [
        (
            Intent.RESEARCH,
            r"\b(?:pubmed|published|clinical trials?|studies|study|research (?:evidence|papers?|articles?)"
            r"|medical literature|(?:research|literature|evidence) (?:says?|shows?|suggests?)|meta-analys[ie]s)\b",
        ),
        (
            Intent.CLAIMS,
            r"\bCLM-\d+|\b(?:submit|start|file|create|open|check|track|list|show)\b.{0,20}\bclaims?\b"
            r"|\bstatus\b.{0,20}\bclaims?\b|\bclaims?\b.{0,10}\bstatus\b",
        ),
        (
            Intent.AUTHORIZATION,
            r"\bPA-\d+|\b(?:submit|start|create|open|check|track|list|show)\b.{0,25}\bauthori[sz]ations?\b"
            r"|\bstatus\b.{0,25}\bauthori[sz]ation\b|\bauthori[sz]ation\b.{0,10}\bstatus\b",
        ),
        (
            Intent.DOCUMENT,
            r"\b(?:which|what|list|show|find)\b.{0,20}\bdocuments\b|\b(?:upload|processing status|latest version)\b",
        ),
    ]

    def classify(self, question: str, history: list[dict]) -> Classification:
        # "How do I submit a claim?" asks what the policy says. "Submit a claim" asks for work to be done.
        about_rules = "status" not in question.lower() and re.match(self._RULES_QUESTION, question, re.IGNORECASE)
        for intent, pattern in self._RULES:
            if about_rules and intent in (Intent.CLAIMS, Intent.AUTHORIZATION):
                continue
            if re.search(pattern, question, re.IGNORECASE):
                return Classification(intent, question)
        return Classification(Intent.KNOWLEDGE, question)

    def read_case(self, path: CasePath, question: str) -> CaseRequest:
        def first(pattern: str) -> str | None:
            match = re.search(pattern, question, re.IGNORECASE)
            return match.group(1).strip() if match else None

        number = first(r"\b((?:CLM|PA)-\d{8})\b")
        if number or not re.search(r"\b(?:start|create|open|submit|file|request|new)\b", question, re.IGNORECASE):
            return CaseRequest(action="track", number=number.upper() if number else None)
        fields = {
            "member_reference": first(r"\b(TEST-\d+)\b"),
            "service_code": first(r"\bcode\s+([A-Za-z0-9]{5})\b"),
            "description": first(r"\bfor (?:an? |the )?(?!member\b)([^,.;]+?)(?= on \d| because\b|[,.;]|$)"),
        }
        if path == "claims":
            amount = first(r"\$\s?(\d[\d,]*(?:\.\d\d)?)") or first(r"\b(\d[\d,]*(?:\.\d\d)?) dollars\b")
            fields["amount"] = amount.replace(",", "") if amount else None
            fields["date_of_service"] = first(r"\b(\d{4}-\d\d-\d\d)\b")
            fields["authorization_number"] = first(r"\b(PA-\d+)\b")
        else:
            fields["urgent"] = bool(re.search(r"\burgent\b", question, re.IGNORECASE))
            fields["supporting_information"] = first(r"\bbecause\s+(.+)$")
        return CaseRequest(action="start", fields={k: v for k, v in fields.items() if v not in (None, "")})

    def draft(self, question: str, passages: list[SearchHit], problems: list[str]) -> Draft:
        wanted = content_words(question) - content_words(" ".join(REQUEST_WORDS))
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
    intent: Literal["knowledge", "document", "research", "claims", "authorization", "clinical_decision", "small_talk"]
    standalone_question: str


class _CaseOutput(BaseModel):
    action: Literal["start", "track"]
    number: str | None
    member_reference: str | None
    service_code: str | None
    description: str | None
    amount: float | None
    date_of_service: str | None
    authorization_number: str | None
    urgent: bool | None
    supporting_information: str | None


CASE_FIELDS = {
    "claims": ("amount", "date_of_service", "authorization_number"),
    "authorizations": ("urgent", "supporting_information"),
}


class _AnswerOutput(BaseModel):
    sufficient: bool
    answer: str
    sources_disagree: bool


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
        self._capture_content = settings.langfuse_capture_content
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
        attributes = {
            "langfuse.observation.type": "generation",
            "langfuse.version": prompts.VERSION,
            "gen_ai.request.model": self.name,
        }
        with span(schema.__name__.strip("_").removesuffix("Output").lower(), agents=True, **attributes) as current:
            if self._capture_content:
                current.set_attribute("langfuse.observation.input", mask_identifiers(f"{system}\n\n{user}"))
            try:
                model = self._model.with_structured_output(schema, method="json_schema", include_raw=True)
                result = model.invoke([("system", system), ("user", user)])
            except Exception as exc:
                logger.exception("language model call failed")
                raise ApiError(
                    503, "llm_unavailable", "The language model isn't available right now. Try again soon."
                ) from exc
            usage = result["raw"].usage_metadata or {}
            for direction in ("input", "output"):
                current.set_attribute(f"gen_ai.usage.{direction}_tokens", usage.get(f"{direction}_tokens", 0))
            if self._capture_content:
                current.set_attribute("langfuse.observation.output", mask_identifiers(str(result["raw"].content)))
            if result["parsed"] is None:
                raise ApiError(503, "llm_unavailable", "The language model gave no usable answer. Try again.")
            return result["parsed"]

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

    def read_case(self, path: CasePath, question: str) -> CaseRequest:
        label = "claim" if path == "claims" else "prior authorization request"
        request = f"<request>\n{question}\n</request>"
        result = self._ask(_CaseOutput, prompts.READ_CASE.format(label=label), request)
        names = ("member_reference", "service_code", "description", *CASE_FIELDS[path])
        fields = {name: value for name in names if (value := getattr(result, name)) not in (None, "")}
        return CaseRequest(action=result.action, number=result.number, fields=fields)

    def draft(self, question: str, passages: list[SearchHit], problems: list[str]) -> Draft:
        user = f"{self._sources(passages)}\n<question>\n{question}\n</question>"
        if problems:
            user += "\nYour last answer was refused for these reasons. Fix them:\n- " + "\n- ".join(problems)
        result = self._ask(_AnswerOutput, prompts.ANSWER, user)
        # Models also write [1, 2] for [1][2].
        answer = re.sub(
            r"\[\d{1,2}(?:\s*[,;]\s*\d{1,2})+\]",
            lambda match: "".join(f"[{number}]" for number in re.findall(r"\d+", match.group())),
            result.answer.strip(),
        )
        return Draft(result.sufficient and bool(answer), answer, result.sources_disagree)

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

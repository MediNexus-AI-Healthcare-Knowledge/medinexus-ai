"""Scores answers with RAGAS.

Faithfulness, answer relevancy, context precision and context recall need a language model as the judge. Without one,
only retrieval is scored, by comparing the document sections that were found with those that should have been found.
"""

import asyncio
import importlib.util
import logging
import math
import os
from typing import Protocol

from .config import Settings
from .schemas import EvaluationSample

# RAGAS reports usage to its makers unless this is set before it is imported.
os.environ["RAGAS_DO_NOT_TRACK"] = "true"

logger = logging.getLogger(__name__)


class Scorer(Protocol):
    name: str

    def score(self, sample: EvaluationSample) -> dict[str, float | None]:
        """A metric that could not be calculated is None. That is not the same as zero."""


class SectionScorer:
    """Needs no language model."""

    name = "document sections, without an AI judge"

    def __init__(self):
        from ragas.metrics import _IDBasedContextPrecision, _IDBasedContextRecall

        self._metrics = {"section_precision": _IDBasedContextPrecision(), "section_recall": _IDBasedContextRecall()}

    def score(self, sample: EvaluationSample) -> dict[str, float | None]:
        from ragas import SingleTurnSample

        if not sample.reference_sections:
            return {}
        turn = SingleTurnSample(
            retrieved_context_ids=list(dict.fromkeys(sample.sections)), reference_context_ids=sample.reference_sections
        )
        return asyncio.run(_collect({name: metric.single_turn_ascore(turn) for name, metric in self._metrics.items()}))


class RagasScorer:
    """The four RAGAS metrics, judged by a language model."""

    def __init__(self, settings: Settings):
        self._settings = settings
        self._sections = SectionScorer()
        self.name = settings.judge_model

    def score(self, sample: EvaluationSample) -> dict[str, float | None]:
        return self._sections.score(sample) | asyncio.run(self._judge(sample))

    async def _judge(self, sample: EvaluationSample) -> dict[str, float | None]:
        from openai import AsyncOpenAI
        from ragas.embeddings import OpenAIEmbeddings
        from ragas.llms import llm_factory
        from ragas.metrics.collections import AnswerRelevancy, ContextPrecision, ContextRecall, Faithfulness

        settings = self._settings
        # One client for each run of the event loop, because its connections belong to that loop.
        async with AsyncOpenAI(base_url=settings.judge_base_url, api_key=self._api_key(), timeout=120) as client:
            llm = llm_factory(settings.judge_model, client=client)
            question, contexts = sample.question, sample.contexts
            scores = {
                "faithfulness": Faithfulness(llm=llm).ascore(
                    user_input=question, response=sample.answer, retrieved_contexts=contexts
                ),
                "context_precision": ContextPrecision(llm=llm).ascore(
                    user_input=question, reference=sample.reference, retrieved_contexts=contexts
                ),
                "context_recall": ContextRecall(llm=llm).ascore(
                    user_input=question, retrieved_contexts=contexts, reference=sample.reference
                ),
            }
            if settings.judge_embedding_model:
                embeddings = OpenAIEmbeddings(client=client, model=settings.judge_embedding_model)
                relevancy = AnswerRelevancy(llm=llm, embeddings=embeddings)
                scores["answer_relevancy"] = relevancy.ascore(user_input=question, response=sample.answer)
            return await _collect(scores)

    def _api_key(self):
        if self._settings.judge_api_key:
            return self._settings.judge_api_key.get_secret_value()
        if self._settings.judge_provider != "azure":
            return "not-needed"
        from azure.identity import DefaultAzureCredential, get_bearer_token_provider

        token = get_bearer_token_provider(DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default")

        async def provide() -> str:
            return await asyncio.to_thread(token)

        return provide


async def _collect(scores: dict) -> dict[str, float | None]:
    results = {}
    for name, pending in scores.items():
        try:
            result = await pending
            value = float(getattr(result, "value", result))
            results[name] = None if math.isnan(value) else round(value, 4)
        except Exception:
            # One failed metric must not lose the others. The text of the error can hold the answer, so it isn't kept.
            logger.warning("metric failed", extra={"metric": name}, exc_info=logger.isEnabledFor(logging.DEBUG))
            results[name] = None
    return results


def ragas_installed() -> bool:
    return importlib.util.find_spec("ragas") is not None


def build_scorer(settings: Settings) -> Scorer:
    return SectionScorer() if settings.judge_provider == "none" else RagasScorer(settings)

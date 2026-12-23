import hashlib
import math
import re
from collections import Counter
from itertools import pairwise
from typing import Protocol

from ..config import Settings

BATCH_SIZE = 64


class Embedder(Protocol):
    dimensions: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashingEmbedder:
    """Development only. Matches on shared words and word parts, and doesn't understand meaning."""

    dimensions = 512

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def _embed(self, text: str) -> list[float]:
        words = re.findall(r"[a-z0-9]+", text.lower())
        features = Counter(words)
        features.update(f"{a} {b}" for a, b in pairwise(words))
        features.update(f"#{word[:5]}" for word in words if len(word) > 5)
        vector = [0.0] * self.dimensions
        for feature, count in features.items():
            digest = hashlib.blake2b(feature.encode(), digest_size=8).digest()
            sign = 1 if digest[0] & 1 else -1
            vector[int.from_bytes(digest[1:5]) % self.dimensions] += sign * (1 + math.log(count))
        length = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / length for v in vector]


class OpenAIEmbedder:
    """Azure AI Foundry through its v1 API, or another server with the same API."""

    def __init__(self, settings: Settings):
        from openai import OpenAI

        self.dimensions = settings.embedding_dimensions
        self._model = settings.embedding_model
        # Other servers, such as Ollama, may not accept a requested size.
        self._send_dimensions = settings.embedding_provider == "azure"
        if settings.embedding_api_key:
            api_key = settings.embedding_api_key.get_secret_value()
        elif settings.embedding_provider == "azure":
            from azure.identity import DefaultAzureCredential, get_bearer_token_provider

            api_key = get_bearer_token_provider(
                DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default"
            )
        else:
            api_key = "not-needed"
        self._client = OpenAI(base_url=settings.embedding_base_url, api_key=api_key, timeout=60, max_retries=3)

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        extra = {"dimensions": self.dimensions} if self._send_dimensions else {}
        for start in range(0, len(texts), BATCH_SIZE):
            batch = texts[start : start + BATCH_SIZE]
            result = self._client.embeddings.create(model=self._model, input=batch, encoding_format="float", **extra)
            vectors += [item.embedding for item in sorted(result.data, key=lambda item: item.index)]
        if vectors and len(vectors[0]) != self.dimensions:
            raise RuntimeError(
                f"the model returned {len(vectors[0])} dimensions. Set EMBEDDING_DIMENSIONS={len(vectors[0])}."
            )
        return vectors


def build_embedder(settings: Settings) -> Embedder:
    return HashingEmbedder() if settings.embedding_provider == "hashing" else OpenAIEmbedder(settings)

import logging
import time
from functools import cached_property
from typing import Protocol

from langchain_google_genai import GoogleGenerativeAIEmbeddings

from assistant.config import Settings

log = logging.getLogger(__name__)

DIMENSIONS = 768


class Embedder(Protocol):
    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_queries(self, texts: list[str]) -> list[list[float]]: ...


class Reranker(Protocol):
    def score(self, question: str, texts: list[str]) -> list[float]: ...


class GeminiEmbedder:
    def __init__(self, settings: Settings, batch_size: int = 50, pause: float = 65):
        if settings.gemini_api_key is None:
            raise RuntimeError("Set GEMINI_API_KEY to search the sources")
        self._client = GoogleGenerativeAIEmbeddings(
            model=settings.embedding_model,
            google_api_key=settings.gemini_api_key,
            output_dimensionality=DIMENSIONS,
        )
        self._batch_size = batch_size
        self._pause = pause

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch_size):
            vectors += self._embed(texts[start : start + self._batch_size], "RETRIEVAL_DOCUMENT", attempts=5)
        return vectors

    def embed_queries(self, texts: list[str], attempts: int = 1) -> list[list[float]]:
        return self._embed(texts, "RETRIEVAL_QUERY", attempts)

    def _embed(self, texts: list[str], task: str, attempts: int) -> list[list[float]]:
        """The free tier has a per-minute quota, so indexing waits a minute before trying again."""
        for attempt in range(1, attempts + 1):
            try:
                return self._client.embed_documents(texts, task_type=task, output_dimensionality=DIMENSIONS)
            except Exception as exc:
                if attempt == attempts or "429" not in str(exc):
                    raise
                log.info("Embedding quota reached, waiting %.0fs", self._pause)
                time.sleep(self._pause)
        raise AssertionError("unreachable")


class CrossEncoderReranker:
    """Loaded on first use. Needs the optional "rerank" dependencies."""

    def __init__(self, model: str):
        self._name = model

    @cached_property
    def _model(self):
        from sentence_transformers import CrossEncoder

        return CrossEncoder(self._name, device="cpu", max_length=512)

    def score(self, question: str, texts: list[str]) -> list[float]:
        return self._model.predict([(question, text) for text in texts], batch_size=16).tolist()

from functools import cached_property
from typing import Protocol

from assistant.config import Settings


class Embedder(Protocol):
    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_queries(self, texts: list[str]) -> list[list[float]]: ...


class Reranker(Protocol):
    def score(self, question: str, texts: list[str]) -> list[float]: ...


class E5Embedder:
    def __init__(self, model: str):
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model, device="cpu")

    def _encode(self, texts: list[str]) -> list[list[float]]:
        return self._model.encode(texts, normalize_embeddings=True, batch_size=16).tolist()

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return self._encode([f"passage: {t}" for t in texts])

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        return self._encode([f"query: {t}" for t in texts])


class CrossEncoderReranker:
    def __init__(self, model: str):
        self._name = model

    @cached_property
    def _model(self):
        from sentence_transformers import CrossEncoder

        return CrossEncoder(self._name, device="cpu", max_length=512)

    def score(self, question: str, texts: list[str]) -> list[float]:
        return self._model.predict([(question, text) for text in texts], batch_size=16).tolist()


def load_embedder(settings: Settings) -> Embedder:
    return E5Embedder(settings.embedding_model)


def load_reranker(settings: Settings) -> Reranker:
    return CrossEncoderReranker(settings.reranker_model)

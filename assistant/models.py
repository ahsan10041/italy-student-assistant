import logging
import tempfile
from functools import cached_property
from pathlib import Path
from threading import Lock
from typing import Protocol

import httpx
import numpy as np
import onnxruntime
from tokenizers import Tokenizer

from assistant.config import Settings

log = logging.getLogger(__name__)

MODEL_URL = "https://huggingface.co/{name}/resolve/{revision}/{file}"
MAX_TOKENS = 512


class Embedder(Protocol):
    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_queries(self, texts: list[str]) -> list[list[float]]: ...


class Reranker(Protocol):
    def score(self, question: str, texts: list[str]) -> list[float]: ...


class E5Embedder:
    """Multilingual E5, quantized to 8 bits, so it runs on a small CPU without a hosted API."""

    def __init__(self, settings: Settings):
        self._name = settings.embedding_model
        self._revision = settings.embedding_revision
        self._folder = settings.model_folder or Path(tempfile.gettempdir()) / "models"
        self._lock = Lock()
        self._loaded: tuple[Tokenizer, onnxruntime.InferenceSession] | None = None

    def load(self) -> tuple[Tokenizer, onnxruntime.InferenceSession]:
        """Downloads the model the first time. The lock keeps two requests from doing it at once."""
        with self._lock:
            if self._loaded is None:
                model = self._file("onnx/model_quantized.onnx")
                session = onnxruntime.InferenceSession(model, providers=["CPUExecutionProvider"])
                self._loaded = self._load_tokenizer(), session
            return self._loaded

    def _load_tokenizer(self) -> Tokenizer:
        tokenizer = Tokenizer.from_file(str(self._file("tokenizer.json")))
        tokenizer.enable_truncation(MAX_TOKENS)
        tokenizer.enable_padding(pad_id=tokenizer.token_to_id("<pad>"), pad_token="<pad>")
        return tokenizer

    def _file(self, name: str) -> Path:
        path = self._folder / self._name.replace("/", "--") / self._revision / name
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            download(MODEL_URL.format(name=self._name, revision=self._revision, file=name), path)
        return path

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return self._embed([f"passage: {t}" for t in texts])

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        return self._embed([f"query: {t}" for t in texts])

    def _embed(self, texts: list[str], batch_size: int = 8) -> list[list[float]]:
        tokenizer, session = self.load()
        names = {i.name for i in session.get_inputs()}
        vectors: list[list[float]] = []
        for start in range(0, len(texts), batch_size):
            encoded = tokenizer.encode_batch(texts[start : start + batch_size])
            ids = np.array([e.ids for e in encoded], dtype=np.int64)
            mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)
            inputs = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
            hidden = session.run(None, {k: v for k, v in inputs.items() if k in names})[0]
            vectors += mean_pool(hidden, mask).tolist()
        return vectors


def mean_pool(hidden: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Average the token vectors, skip padding, and scale each result to length 1."""
    weights = mask[..., None].astype(hidden.dtype)
    mean = (hidden * weights).sum(axis=1) / weights.sum(axis=1)
    return mean / np.linalg.norm(mean, axis=1, keepdims=True)


def download(url: str, path: Path) -> None:
    """Writes to a temporary name first, so an interrupted download is never used."""
    log.info("Downloading %s", url)
    with (
        httpx.stream("GET", url, follow_redirects=True, timeout=60) as response,
        tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file,
    ):
        response.raise_for_status()
        for block in response.iter_bytes(1 << 20):
            file.write(block)
    Path(file.name).replace(path)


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

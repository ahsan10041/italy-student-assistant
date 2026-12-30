import hashlib
import os
import re
from datetime import UTC, datetime

import numpy as np
import psycopg
import pytest

from assistant.config import Settings
from assistant.schemas import Chunk, Passage, Source
from assistant.store import Store

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


class WordEmbedder:
    """Deterministic stand-in: texts that share words get similar vectors."""

    def _embed(self, text: str) -> list[float]:
        vector = np.zeros(768)
        for word in re.findall(r"\w+", text.lower()):
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 768] += 1
        return (vector / (np.linalg.norm(vector) or 1)).tolist()

    def embed_passages(self, texts):
        return [self._embed(t) for t in texts]

    embed_queries = embed_passages


class OverlapReranker:
    def score(self, question, texts):
        words = set(re.findall(r"\w+", question.lower()))
        return [float(len(words & set(re.findall(r"\w+", t.lower())))) for t in texts]


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, database_url=DATABASE_URL or "", top_k=3)


@pytest.fixture
def store():
    if not DATABASE_URL:
        pytest.skip("Set TEST_DATABASE_URL to run database tests")
    with psycopg.connect(DATABASE_URL, autocommit=True) as connection:
        connection.execute("DROP TABLE IF EXISTS chunks, documents, usage")
    store = Store(DATABASE_URL)
    yield store
    store.close()


def make_source(id: str, language: str = "it") -> Source:
    return Source(
        id=id, title=f"Title {id}", publisher="Office", url=f"https://example.org/{id}", language=language
    )


def add_document(store: Store, id: str, texts: list[str], language: str = "it") -> None:
    chunks = [Chunk(position=i, heading=f"Title {id}", page=None, content=t) for i, t in enumerate(texts)]
    store.replace_document(make_source(id, language), "v1", "words", chunks, WordEmbedder().embed_passages(texts))


def make_passage(chunk_id: int, content: str, document_id: str = "doc") -> Passage:
    return Passage(
        chunk_id=chunk_id, document_id=document_id, title="Title", publisher="Office", url="https://example.org",
        language="it", fetched_at=datetime(2026, 12, 30, tzinfo=UTC), heading="Title", page=None, content=content,
    )  # fmt: skip

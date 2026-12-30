from collections import defaultdict
from dataclasses import dataclass

from assistant.config import RetrievalMode, Settings
from assistant.models import Embedder, Reranker
from assistant.schemas import Passage
from assistant.store import Store


@dataclass(frozen=True)
class Query:
    question: str
    italian: str
    english: str


class Retriever:
    def __init__(self, store: Store, embedder: Embedder, reranker: Reranker, settings: Settings):
        self._store = store
        self._embedder = embedder
        self._reranker = reranker
        self._settings = settings

    def search(self, query: Query, mode: RetrievalMode | None = None) -> list[Passage]:
        mode = mode or self._settings.retrieval_mode
        limit = self._settings.candidates

        rankings: list[list[Passage]] = []
        if mode != "keyword":
            texts = list(dict.fromkeys([query.question, query.italian]))
            rankings += [self._store.vector_search(v, limit) for v in self._embedder.embed_queries(texts)]
        if mode != "vector":
            rankings.append(self._store.keyword_search(query.italian, "it", limit))
            rankings.append(self._store.keyword_search(query.english, "en", limit))

        fused = fuse(rankings, self._settings.rrf_k)[:limit]
        if mode == "hybrid_rerank" and fused:
            fused = self._rerank(query.question, fused)
        return fused[: self._settings.top_k]

    def _rerank(self, question: str, passages: list[Passage]) -> list[Passage]:
        scores = self._reranker.score(question, [f"{p.heading}\n{p.content}" for p in passages])
        scored = [p.model_copy(update={"score": s}) for p, s in zip(passages, scores, strict=True)]
        return sorted(scored, key=lambda p: p.score, reverse=True)


def fuse(rankings: list[list[Passage]], k: int) -> list[Passage]:
    """Reciprocal rank fusion: rewards passages that rank well in several lists."""
    scores: dict[int, float] = defaultdict(float)
    passages: dict[int, Passage] = {}
    for ranking in rankings:
        for rank, passage in enumerate(ranking, start=1):
            scores[passage.chunk_id] += 1 / (k + rank)
            passages.setdefault(passage.chunk_id, passage)
    order = sorted(scores, key=lambda chunk_id: (-scores[chunk_id], chunk_id))
    return [passages[i].model_copy(update={"score": scores[i]}) for i in order]

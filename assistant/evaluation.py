import hashlib
import json
import logging
import math
import re
import time
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, TypeVar, get_args

import yaml
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field, model_validator

from assistant import prompts
from assistant.config import RetrievalMode, Settings
from assistant.graph import Assistant
from assistant.llm import GeminiModel
from assistant.models import CrossEncoderReranker, GeminiEmbedder
from assistant.retrieval import Query, Retriever
from assistant.schemas import DraftAnswer, Passage, SearchPlan, Turn
from assistant.store import Store

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

GRADE = """You grade an assistant's answer to a student's question against a reference answer.
Mark it correct only if it gives the key fact of the reference and nothing in it contradicts the reference.
Extra correct detail is fine. Vague answers and answers that miss the key fact are incorrect."""


class Question(BaseModel):
    id: str
    split: Literal["dev", "test"]
    question: str
    sources: list[str] = []
    evidence: str | None = None
    reference: str | None = None

    @property
    def answerable(self) -> bool:
        return self.reference is not None

    @model_validator(mode="after")
    def complete(self) -> "Question":
        given = [bool(self.sources), self.evidence is not None, self.reference is not None]
        if any(given) and not all(given):
            raise ValueError(f"{self.id}: sources, evidence and reference go together")
        if self.evidence:
            re.compile(self.evidence)
        return self

    def found_in(self, passage: Passage) -> bool:
        return passage.document_id in self.sources and bool(
            re.search(self.evidence, " ".join(passage.content.split()), re.IGNORECASE)
        )


class Grade(BaseModel):
    correct: bool
    reason: str = Field(description="One short sentence")


class PatientEmbedder:
    """Reuses query vectors across retrieval modes and waits when the per-minute quota runs out."""

    def __init__(self, embedder: GeminiEmbedder):
        self._embedder = embedder
        self._vectors: dict[str, list[float]] = {}

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return self._embedder.embed_passages(texts)

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        new = [t for t in texts if t not in self._vectors]
        if new:
            self._vectors.update(zip(new, self._embedder.embed_queries(new, attempts=5), strict=True))
        return [self._vectors[t] for t in texts]


PROMPTS = {SearchPlan: [prompts.PLAN, prompts.RETRY], DraftAnswer: [prompts.ANSWER], Grade: [GRADE]}


def patiently[R](call: Callable[[], R], attempts: int = 6, pause: float = 60) -> R:
    """Repeats a call that failed because the free tier was busy or out of requests for the minute."""
    for attempt in range(1, attempts + 1):
        try:
            return call()
        except Exception as exc:
            if attempt == attempts or not any(code in str(exc) for code in ("429", "503")):
                raise
            log.warning("Model unavailable, trying again in %.0f s", pause)
            time.sleep(pause)
    raise AssertionError("unreachable")


class CachedModel:
    """Stores model replies on disk so a run that hits the daily quota can continue later."""

    def __init__(self, model: GeminiModel, settings: Settings, folder: Path):
        self._model = model
        self._chat_models = settings.chat_models
        self._folder = folder
        folder.mkdir(parents=True, exist_ok=True)

    def _cached(self, schema: type[T], key: list, call: Callable[[], T]) -> T:
        version = [self._chat_models, PROMPTS[schema], schema.model_json_schema()]
        digest = hashlib.sha256(json.dumps([version, key]).encode()).hexdigest()
        path = self._folder / f"{digest}.json"
        if path.exists():
            return schema.model_validate_json(path.read_text(encoding="utf-8"))
        result = patiently(call)
        path.write_text(result.model_dump_json(), encoding="utf-8")
        return result

    def plan(self, question: str, history: list[Turn], tried: list[str]) -> SearchPlan:
        key = [question, [t.model_dump() for t in history], tried]
        return self._cached(SearchPlan, key, lambda: self._model.plan(question, history, tried))

    def answer(self, question: str, passages: list[Passage]) -> DraftAnswer:
        key = [question, [[p.heading, p.content] for p in passages]]
        return self._cached(DraftAnswer, key, lambda: self._model.answer(question, passages))

    def grade(self, question: Question, answer: str) -> Grade:
        text = f"Question: {question.question}\nReference: {question.reference}\nAnswer: {answer}"
        messages = [SystemMessage(GRADE), HumanMessage(text)]
        return self._cached(Grade, [text], lambda: self._model.structured(Grade, messages))


def load_questions(path: Path) -> list[Question]:
    questions = [Question.model_validate(item) for item in yaml.safe_load(path.read_text(encoding="utf-8"))]
    duplicates = [i for i, n in Counter(q.id for q in questions).items() if n > 1]
    if duplicates:
        raise ValueError(f"Duplicate question ids: {duplicates}")
    return questions


def missing_evidence(questions: list[Question], passages: list[Passage]) -> list[str]:
    """Questions whose expected evidence is no longer in the indexed sources."""
    return [q.id for q in questions if q.answerable and not any(q.found_in(p) for p in passages)]


def interval(successes: int, total: int) -> tuple[float, float]:
    """95% Wilson interval, which behaves well on small samples."""
    if total == 0:
        return 0.0, 0.0
    z, share = 1.96, successes / total
    centre = share + z * z / (2 * total)
    margin = z * math.sqrt(share * (1 - share) / total + z * z / (4 * total * total))
    scale = 1 + z * z / total
    return max(0.0, (centre - margin) / scale), min(1.0, (centre + margin) / scale)


def evaluate_retrieval(
    questions: list[Question], model: CachedModel, retriever: Retriever
) -> dict[RetrievalMode, dict]:
    results: dict[RetrievalMode, dict] = {}
    answerable = [q for q in questions if q.answerable]
    for mode in get_args(RetrievalMode):
        ranks: dict[str, int | None] = {}
        for q in answerable:
            plan = model.plan(q.question, [], [])
            passages = retriever.search(Query(plan.question, plan.query_it, plan.query_en), mode)
            ranks[q.id] = next((rank for rank, p in enumerate(passages, 1) if q.found_in(p)), None)
        results[mode] = {
            "found": sum(r is not None for r in ranks.values()),
            "total": len(ranks),
            "mrr": sum(1 / r for r in ranks.values() if r) / len(ranks) if ranks else 0.0,
            "ranks": ranks,
        }
    return results


def evaluate_answers(questions: list[Question], model: CachedModel, assistant: Assistant) -> list[dict]:
    rows = []
    for q in questions:
        state = assistant.run(q.question)
        answer = state["answer"]
        row = {
            "id": q.id,
            "question": q.question,
            "answerable": q.answerable,
            "status": answer.status,
            "answer": answer.text,
            "cited": sorted({c.document_id for c in answer.citations}),
            "searches": len(state["tried"]),
            "statements_dropped": len(state["draft"].statements) - len(answer.statements)
            if answer.status == "answered"
            else 0,
        }
        if q.answerable and answer.status == "answered":
            grade = model.grade(q, answer.text)
            row |= {"correct": grade.correct, "reason": grade.reason}
        else:
            row["correct"] = not q.answerable and answer.status != "answered"
        rows.append(row)
        log.info("%s %s: %s", "ok  " if row["correct"] else "FAIL", q.id, answer.status)
    return rows


def share(successes: int, total: int) -> str:
    low, high = interval(successes, total)
    return f"{successes}/{total} ({successes / total:.0%}, 95% CI {low:.0%} to {high:.0%})" if total else "n/a"


def report(split: str, retrieval: dict, rows: list[dict], settings: Settings, documents: list[dict]) -> str:
    chunks = sum(d["chunks"] for d in documents)
    lines = [
        f"# Results: {split} questions",
        "",
        f"{len(documents)} documents, {chunks} chunks. Answers use {settings.retrieval_mode} search."
        f" Answers and grading: {settings.chat_models[0]}.",
        "",
        f"| Retrieval | Evidence in top {settings.top_k} | MRR |",
        "|---|---|---|",
        *(f"| {mode} | {share(r['found'], r['total'])} | {r['mrr']:.2f} |" for mode, r in retrieval.items()),
    ]
    if rows:
        real = [r for r in rows if r["answerable"]]
        unanswerable = [r for r in rows if not r["answerable"]]
        answered = [r for r in real if r["status"] == "answered"]
        lines += [
            "",
            "| Answers | Result |",
            "|---|---|",
            f"| Answerable questions answered correctly | {share(sum(r['correct'] for r in real), len(real))} |",
            f"| Correct when it chose to answer | {share(sum(r['correct'] for r in answered), len(answered))} |",
            "| Questions without an answer in the sources, refused | "
            f"{share(sum(r['correct'] for r in unanswerable), len(unanswerable))} |",
        ]
        wrong = [r for r in rows if not r["correct"]]
        if wrong:
            lines += ["", "Misses:", ""]
            lines += [f"- `{r['id']}` ({r['status']}): {r.get('reason', r['question'])}" for r in wrong]
    return "\n".join(lines) + "\n"


def run_evaluation(settings: Settings, path: Path, output: Path, split: str, answers: bool) -> str:
    questions = [q for q in load_questions(path) if split in ("all", q.split)]
    store = Store(settings.database_url)
    reranker = CrossEncoderReranker(settings.reranker_model)
    retriever = Retriever(store, PatientEmbedder(GeminiEmbedder(settings)), reranker, settings)
    stale = missing_evidence(questions, store.all_passages())
    if stale:
        raise SystemExit(f"Evidence not found in the indexed sources for: {', '.join(stale)}")

    model = CachedModel(GeminiModel(settings), settings, output.parent / ".cache")
    retrieval = evaluate_retrieval(questions, model, retriever)
    rows = evaluate_answers(questions, model, Assistant(model, retriever)) if answers else []

    documents = store.documents()
    text = report(split, retrieval, rows, settings, documents)
    output.mkdir(parents=True, exist_ok=True)
    (output / f"{split}.md").write_text(text, encoding="utf-8")
    details = {
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "settings": settings.model_dump(
            include={
                "chat_models", "embedding_model", "reranker_model", "chunk_size", "chunk_overlap",
                "retrieval_mode", "candidates", "top_k", "rrf_k",
            }
        ),
        "documents": [{"id": d["id"], "chunks": d["chunks"]} for d in documents],
        "retrieval": retrieval,
        "answers": rows,
    }  # fmt: skip
    (output / f"{split}.json").write_text(json.dumps(details, indent=2, ensure_ascii=False), encoding="utf-8")
    return text

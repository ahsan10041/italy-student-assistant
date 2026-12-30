from pathlib import Path

import pytest
from pydantic import ValidationError

from assistant.evaluation import PatientEmbedder, Question, interval, load_questions, missing_evidence, patiently
from assistant.fetching import load_sources
from tests.conftest import make_passage


def test_question_set_matches_the_sources():
    questions = load_questions(Path("evals/questions.yaml"))
    known = {s.id for s in load_sources()}
    assert all(set(q.sources) <= known for q in questions)
    assert sum(not q.answerable for q in questions) >= 8
    assert {q.split for q in questions} == {"dev", "test"}


def test_question_needs_complete_evidence():
    with pytest.raises(ValidationError):
        Question(id="a", split="dev", question="?", reference="Yes")


def test_missing_evidence_checks_the_right_document():
    q = Question(id="a", split="dev", question="?", sources=["doc"], evidence=r"8 giorni", reference="8 days")
    assert missing_evidence([q], [make_passage(1, "entro 8\ngiorni")]) == []
    assert missing_evidence([q], [make_passage(1, "entro 8 giorni", "other")]) == ["a"]


def test_query_vectors_are_reused():
    class Embedder:
        calls = []

        def embed_queries(self, texts, attempts):
            self.calls.append(texts)
            return [[float(len(t))] for t in texts]

    embedder = PatientEmbedder(Embedder())
    assert embedder.embed_queries(["a", "bb"]) == [[1.0], [2.0]]
    assert embedder.embed_queries(["bb", "ccc"]) == [[2.0], [3.0]]
    assert Embedder.calls == [["a", "bb"], ["ccc"]]


def test_busy_model_is_tried_again():
    replies = [RuntimeError("503 UNAVAILABLE"), RuntimeError("429 RESOURCE_EXHAUSTED"), "done"]

    def call():
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    assert patiently(call, pause=0) == "done"


def test_other_errors_are_not_repeated():
    calls = []

    def call():
        calls.append(1)
        raise ValueError("bad request")

    with pytest.raises(ValueError):
        patiently(call, pause=0)
    assert len(calls) == 1


def test_interval_is_wide_for_small_samples():
    low, high = interval(28, 28)
    assert 0.85 < low < 0.9 and high == 1.0

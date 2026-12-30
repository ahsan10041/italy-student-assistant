from assistant.fetching import FetchError
from assistant.ingestion import ingest
from assistant.retrieval import Query, Retriever, fuse
from tests.conftest import OverlapReranker, WordEmbedder, add_document, make_passage, make_source


def test_fusion_rewards_agreement():
    a, b, c = (make_passage(i, str(i)) for i in (1, 2, 3))
    assert [p.chunk_id for p in fuse([[a, b], [c, b]], k=60)] == [2, 1, 3]


def test_keyword_search_stems_and_filters_language(store):
    add_document(store, "it", ["Gli studenti devono rinnovare i permessi", "Orari della biblioteca"])
    add_document(store, "en", ["Students must renew their permits"], "en")
    found = store.keyword_search("rinnovo permesso studente", "it", 5)
    assert [p.content for p in found] == ["Gli studenti devono rinnovare i permessi"]
    assert store.keyword_search("permit renewals", "en", 5)[0].document_id == "en"
    assert store.keyword_search("il di e", "it", 5) == []


def test_every_mode_finds_the_passage(store, settings):
    add_document(store, "a", ["La tassa costa 700 euro", "Il permesso dura un anno", "Orari dello sportello"])
    retriever = Retriever(store, WordEmbedder(), OverlapReranker(), settings)
    query = Query("quanto costa la tassa", "costo tassa", "fee cost")
    for mode in ("keyword", "vector", "hybrid", "hybrid_rerank"):
        assert retriever.search(query, mode)[0].content == "La tassa costa 700 euro", mode


PAGE = "<html><body><article><h1>Guida</h1>" + "<p>{}</p>".format("Testo utile per gli studenti. " * 20)


class FakeFetcher:
    def __init__(self, pages):
        self.pages = pages

    def fetch(self, url):
        if url not in self.pages:
            raise FetchError("HTTP 404")
        return self.pages[url].encode(), "text/html"


def test_ingest_updates_skips_and_keeps_old_version_on_failure(store, settings):
    sources = [make_source("a"), make_source("b")]
    pages = {str(s.url): PAGE for s in sources}
    embedder = WordEmbedder()

    first = ingest(sources, store, embedder, FakeFetcher(pages), settings)
    assert set(first.updated) == {"a", "b"} and not first.failed

    pages[str(sources[0].url)] = PAGE + "<p>Nuova regola importante per tutti gli iscritti.</p>"
    del pages[str(sources[1].url)]
    second = ingest(sources, store, embedder, FakeFetcher(pages), settings)
    assert set(second.updated) == {"a"} and set(second.failed) == {"b"}
    assert {d["id"] for d in store.documents()} == {"a", "b"}

    third = ingest(sources[:1], store, embedder, FakeFetcher(pages), settings)
    assert third.unchanged == ["a"]
    assert {d["id"] for d in store.documents()} == {"a"}


def test_question_limits(store):
    assert store.record_question("a", 1, 3)
    assert not store.record_question("a", 1, 3)
    assert store.record_question("b", 1, 3) and store.record_question("c", 1, 3)
    assert not store.record_question("d", 1, 3)


def test_changing_the_embedding_model_drops_old_vectors(store, settings):
    add_document(store, "a", ["Testo vecchio"])
    ingest([make_source("a")], store, WordEmbedder(), FakeFetcher({}), settings)
    assert store.documents() == []

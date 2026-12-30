import asyncio

import pytest
from fastapi.testclient import TestClient

from assistant.api import create_app
from assistant.graph import Assistant
from assistant.mcp_server import create_server
from assistant.schemas import DraftAnswer, Quote, SearchPlan, Statement, Turn
from tests.conftest import make_passage

PASSAGE = make_passage(1, "Si può lavorare fino a 20 ore settimanali.")
GOOD = DraftAnswer(
    answerable=True,
    statements=[Statement(text="Up to 20 hours a week.", quotes=[Quote(passage=1, text="20 ore settimanali")])],
)
INVENTED = DraftAnswer(
    answerable=True, statements=[Statement(text="No limit.", quotes=[Quote(passage=1, text="nessun limite")])]
)
UNKNOWN = DraftAnswer(answerable=False, statements=[])


class ScriptedModel:
    def __init__(self, drafts, in_scope=True):
        self.drafts = list(drafts)
        self.in_scope = in_scope
        self.plans = []

    def plan(self, question, history, tried):
        self.plans.append((question, history, tried))
        return SearchPlan(in_scope=self.in_scope, question=question, query_it="ore lavoro", query_en="work hours")

    def answer(self, question, passages):
        return self.drafts.pop(0)


class FixedRetriever:
    def __init__(self, passages=(PASSAGE,)):
        self.passages = list(passages)
        self.queries = []

    def search(self, query, mode=None):
        self.queries.append(query)
        return self.passages


class FakeStore:
    def __init__(self, documents):
        self._documents = documents

        self.clients = []

    def documents(self):
        return self._documents

    def record_question(self, client, per_hour, per_day):
        self.clients.append(client)
        return len(self.clients) <= per_hour

    def close(self):
        pass


def test_answers_with_citation():
    answer = Assistant(ScriptedModel([GOOD]), FixedRetriever()).ask("How many hours?")
    assert answer.status == "answered"
    assert answer.citations[0].quotes == ["20 ore settimanali"]


@pytest.mark.parametrize("bad", [INVENTED, UNKNOWN])
def test_searches_again_when_the_first_draft_fails(bad):
    model = ScriptedModel([bad, GOOD])
    assert Assistant(model, FixedRetriever()).ask("How many hours?").status == "answered"
    assert model.plans[1][2] == ["ore lavoro / work hours"]


def test_definition_is_kept_without_figures():
    draft = DraftAnswer(definition="A code that identifies you.", answerable=False, statements=[])
    answer = Assistant(ScriptedModel([draft]), FixedRetriever()).ask("What is a codice fiscale?")
    assert answer.status == "answered" and answer.text == "A code that identifies you."

    risky = GOOD.model_copy(update={"definition": "It costs 50 euros."})
    assert Assistant(ScriptedModel([risky]), FixedRetriever()).ask("What is it?").definition is None


def test_gives_up_after_two_searches():
    model = ScriptedModel([UNKNOWN, INVENTED])
    answer = Assistant(model, FixedRetriever()).ask("How many hours?")
    assert answer.status == "not_found" and not answer.statements
    assert len(model.plans) == 2


def test_off_topic_question_is_refused_without_searching():
    retriever = FixedRetriever()
    assert Assistant(ScriptedModel([], in_scope=False), retriever).ask("Write a poem").status == "out_of_scope"
    assert retriever.queries == []


@pytest.mark.parametrize(
    "message", ["Hello", "hey!", "Thank you so much", "what can you do?", "assalam o alaikum", "hi"]
)
def test_small_talk_gets_a_reply_without_a_model_call(message):
    model = ScriptedModel([])
    answer = Assistant(model, FixedRetriever()).ask(message)
    assert answer.status == "small_talk" and answer.message and model.plans == []


def test_greeting_with_a_question_is_a_question():
    assert Assistant(ScriptedModel([GOOD]), FixedRetriever()).ask("Hi, can I work?").status == "answered"


def test_history_reaches_the_planner():
    model = ScriptedModel([GOOD])
    history = [Turn(role="user", content="I have a study permit")]
    Assistant(model, FixedRetriever()).ask("Can I work?", history)
    assert model.plans[0][1] == history


def client(settings, drafts, documents=({"id": "a", "chunks": 3},)):
    def build(_):
        return Assistant(ScriptedModel(drafts), FixedRetriever()), FakeStore(list(documents))

    return TestClient(create_app(build, settings))


def test_api_answers_and_validates(settings):
    with client(settings, [GOOD]) as api:
        assert api.get("/api/health").json() == {"status": "ok", "documents": 1, "chunks": 3}
        assert "Italy Student Assistant" in api.get("/").text
        assert api.get("/static/geist.woff2").status_code == 200
        assert api.post("/api/ask", json={"question": "How many hours?"}).json()["status"] == "answered"
        assert api.post("/api/ask", json={"question": ""}).status_code == 422


def test_api_streams_stages_then_answer(settings):
    with client(settings, [GOOD]) as api:
        text = api.post("/api/ask/stream", json={"question": "How many hours?"}).text
    assert text.index("event: stage") < text.index("event: answer")
    assert '"queries": ["ore lavoro", "work hours"]' in text and '"drafted": 1' in text


def test_api_reports_failures_without_details(settings):
    with client(settings, []) as api:
        response = api.post("/api/ask", json={"question": "How many hours?"})
        assert response.status_code == 503 and "pop" not in response.text
        assert "event: error" in api.post("/api/ask/stream", json={"question": "How many hours?"}).text


def test_api_limits_questions(settings):
    settings.questions_per_hour = 1
    with client(settings, [GOOD, GOOD]) as api:
        assert api.post("/api/ask", json={"question": "How many hours?"}).status_code == 200
        assert api.post("/api/ask", json={"question": "How many hours?"}).status_code == 429


def test_vercel_clients_are_told_apart_and_not_stored_as_addresses(settings):
    settings.vercel = True
    with client(settings, [GOOD, GOOD]) as api:
        for address in ("1.2.3.4", "5.6.7.8"):
            api.post("/api/ask", json={"question": "How many hours?"}, headers={"x-real-ip": address})
        clients = api.app.state.store.clients
    assert len(set(clients)) == 2 and "1.2.3.4" not in clients


def test_mcp_tools():
    server = create_server(FixedRetriever(), FakeStore([]))
    assert {t.name for t in asyncio.run(server.list_tools())} == {"search_official_sources", "list_sources"}

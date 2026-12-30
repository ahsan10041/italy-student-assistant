from collections.abc import Iterator
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from assistant import prompts
from assistant.llm import AssistantModel
from assistant.retrieval import Query, Retriever
from assistant.schemas import Answer, DraftAnswer, Passage, SearchPlan, Turn
from assistant.smalltalk import small_talk
from assistant.verification import checked_definition, verify

MAX_SEARCHES = 2


class State(TypedDict, total=False):
    question: str
    history: list[Turn]
    plan: SearchPlan
    tried: list[str]
    passages: list[Passage]
    draft: DraftAnswer
    answer: Answer


class Assistant:
    """plan -> retrieve -> draft -> verify, with one more search when nothing holds up."""

    def __init__(self, model: AssistantModel, retriever: Retriever):
        self._model = model
        self._retriever = retriever

        graph = StateGraph(State)
        graph.add_node("plan", self._plan)
        graph.add_node("retrieve", self._retrieve)
        graph.add_node("draft", self._draft)
        graph.add_node("verify", self._verify)
        graph.add_node("refuse", self._refuse)
        graph.add_node("chat", self._chat)
        graph.add_conditional_edges(START, self._after_start, ["chat", "plan"])
        graph.add_edge("chat", END)
        graph.add_conditional_edges("plan", self._after_plan, ["retrieve", "refuse"])
        graph.add_edge("retrieve", "draft")
        graph.add_edge("draft", "verify")
        graph.add_conditional_edges("verify", self._after_verify, ["plan", "refuse", END])
        graph.add_edge("refuse", END)
        self._graph = graph.compile()

    def ask(self, question: str, history: list[Turn] | None = None) -> Answer:
        return self.run(question, history)["answer"]

    def run(self, question: str, history: list[Turn] | None = None) -> State:
        return self._graph.invoke(self._start(question, history))

    def stream(self, question: str, history: list[Turn] | None = None) -> Iterator[tuple[str, State]]:
        for update in self._graph.stream(self._start(question, history), stream_mode="updates"):
            yield from ((node, values or {}) for node, values in update.items())

    @staticmethod
    def _start(question: str, history: list[Turn] | None) -> State:
        return {"question": question, "history": history or [], "tried": []}

    def _chat(self, state: State) -> State:
        return {"answer": Answer(status="small_talk", message=small_talk(state["question"]))}

    def _plan(self, state: State) -> State:
        plan = self._model.plan(state["question"], state["history"], state["tried"])
        if state["tried"]:
            plan = plan.model_copy(update={"in_scope": True})
        return {"plan": plan, "tried": [*state["tried"], f"{plan.query_it} / {plan.query_en}"]}

    def _retrieve(self, state: State) -> State:
        plan = state["plan"]
        return {"passages": self._retriever.search(Query(plan.question, plan.query_it, plan.query_en))}

    def _draft(self, state: State) -> State:
        if not state["passages"]:
            return {"draft": DraftAnswer(answerable=False, statements=[])}
        return {"draft": self._model.answer(state["plan"].question, state["passages"])}

    def _verify(self, state: State) -> State:
        draft = state["draft"]
        definition = checked_definition(draft.definition)
        statements, citations = [], []
        if draft.answerable:
            statements, citations = verify(draft, state["passages"], state["question"])
        if not statements and not definition:
            return {}
        return {
            "answer": Answer(status="answered", definition=definition, statements=statements, citations=citations)
        }

    def _refuse(self, state: State) -> State:
        if state["plan"].in_scope:
            return {"answer": Answer(status="not_found", message=prompts.NOT_FOUND)}
        return {"answer": Answer(status="out_of_scope", message=prompts.OUT_OF_SCOPE)}

    @staticmethod
    def _after_start(state: State) -> str:
        return "chat" if small_talk(state["question"]) else "plan"

    @staticmethod
    def _after_plan(state: State) -> str:
        return "retrieve" if state["plan"].in_scope else "refuse"

    @staticmethod
    def _after_verify(state: State) -> str:
        if "answer" in state:
            return END
        return "plan" if len(state["tried"]) < MAX_SEARCHES else "refuse"

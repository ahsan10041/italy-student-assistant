import logging
import time
from typing import Protocol, TypeVar

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel

from assistant import prompts
from assistant.config import Settings
from assistant.schemas import DraftAnswer, Passage, SearchPlan, Turn

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class AssistantModel(Protocol):
    def plan(self, question: str, history: list[Turn], tried: list[str]) -> SearchPlan: ...

    def answer(self, question: str, passages: list[Passage]) -> DraftAnswer: ...


class GeminiModel:
    def __init__(self, settings: Settings):
        if settings.gemini_api_key is None:
            raise RuntimeError("Set GEMINI_API_KEY to generate answers")
        limiter = None
        if settings.requests_per_minute:
            limiter = InMemoryRateLimiter(requests_per_second=settings.requests_per_minute / 60, max_bucket_size=5)
        self._waits = settings.retry_waits
        self._models: list[BaseChatModel] = [
            ChatGoogleGenerativeAI(
                model=name,
                google_api_key=settings.gemini_api_key,
                temperature=0,
                timeout=60,
                max_retries=1,
                rate_limiter=limiter,
            )
            for name in settings.chat_models
        ]

    def structured(self, schema: type[T], messages: list[BaseMessage]) -> T:
        first, *others = [m.with_structured_output(schema, method="json_schema") for m in self._models]
        chain = first.with_fallbacks(others)
        for wait in self._waits:
            try:
                return chain.invoke(messages)
            except Exception as exc:
                log.warning("Every model failed, trying again in %d s: %s", wait, exc)
                time.sleep(wait)
        return chain.invoke(messages)

    def plan(self, question: str, history: list[Turn], tried: list[str]) -> SearchPlan:
        system = prompts.PLAN
        if tried:
            system += "\n\n" + prompts.RETRY.format(tried="\n".join(f"- {q}" for q in tried))
        conversation = "\n".join(f"{turn.role}: {turn.content}" for turn in history[-6:])
        text = f"Conversation so far:\n{conversation}\n\nLast question: {question}" if history else question
        return self.structured(SearchPlan, [SystemMessage(system), HumanMessage(text)])

    def answer(self, question: str, passages: list[Passage]) -> DraftAnswer:
        text = f"{format_passages(passages)}\n\nQuestion: {question}"
        return self.structured(DraftAnswer, [SystemMessage(prompts.ANSWER), HumanMessage(text)])


def format_passages(passages: list[Passage]) -> str:
    return "\n\n".join(
        f'<passage number="{number}" publisher="{p.publisher}" title="{p.heading}">\n{p.content}\n</passage>'
        for number, p in enumerate(passages, start=1)
    )

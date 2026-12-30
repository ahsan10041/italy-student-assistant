from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl

Language = Literal["it", "en"]


class Source(BaseModel):
    id: str
    title: str
    publisher: str
    url: HttpUrl
    language: Language


class Chunk(BaseModel):
    position: int
    heading: str
    page: int | None
    content: str


class Passage(BaseModel):
    chunk_id: int
    document_id: str
    title: str
    publisher: str
    url: str
    language: Language
    fetched_at: datetime
    heading: str
    page: int | None
    content: str
    score: float = 0.0


class SearchPlan(BaseModel):
    """How to search the official sources for the student's question."""

    in_scope: bool = Field(description="True if the question is about studying, living or working in Italy")
    question: str = Field(description="The question in English, rewritten to make sense without the chat history")
    query_it: str = Field(description="Italian search query using the official Italian terms")
    query_en: str = Field(description="English search query, keeping official terms such as codice fiscale")


class Quote(BaseModel):
    passage: int = Field(description="Number of the passage the quote comes from")
    text: str = Field(description="Short exact quote copied from that passage, in its original language")


class Statement(BaseModel):
    text: str = Field(description="One or two sentences answering part of the question")
    quotes: list[Quote] = Field(description="Quotes that prove everything the statement says")


class DraftAnswer(BaseModel):
    """An answer built only from the numbered passages."""

    definition: str = Field(
        default="",
        description="What the term means, only when the student asks what something is. Otherwise empty",
    )
    answerable: bool = Field(description="True only if the passages contain the answer")
    statements: list[Statement] = Field(description="Empty when answerable is false")


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class Citation(BaseModel):
    number: int
    document_id: str
    title: str
    publisher: str
    url: str
    page: int | None
    heading: str
    fetched_at: datetime
    quotes: list[str]


class CitedStatement(BaseModel):
    text: str
    citations: list[int]


class Answer(BaseModel):
    status: Literal["answered", "not_found", "out_of_scope", "small_talk"]
    definition: str | None = None
    statements: list[CitedStatement] = []
    citations: list[Citation] = []
    message: str | None = None

    @property
    def text(self) -> str:
        parts = [self.definition, *(s.text for s in self.statements), self.message]
        return " ".join(p for p in parts if p)

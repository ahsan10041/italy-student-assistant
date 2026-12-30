from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

RetrievalMode = Literal["keyword", "vector", "hybrid", "hybrid_rerank"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://postgres:postgres@localhost:5432/assistant"
    gemini_api_key: SecretStr | None = None

    chat_models: list[str] = ["gemini-3.5-flash-lite", "gemini-2.5-flash-lite"]
    requests_per_minute: float = 10
    embedding_model: str = "gemini-embedding-001"
    reranker_model: str = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"

    chunk_size: int = 1000
    chunk_overlap: int = 150

    retrieval_mode: RetrievalMode = "vector"
    candidates: int = 20
    top_k: int = 6
    rrf_k: int = 60

    questions_per_hour: int = 15
    questions_per_day: int = 200
    vercel: bool = False

    @field_validator("database_url", "gemini_api_key", mode="before")
    @classmethod
    def strip_pasted_whitespace(cls, value: object) -> object:
        return value.strip().strip("\"'") if isinstance(value, str) else value


@lru_cache
def get_settings() -> Settings:
    return Settings()

import logging
from threading import Thread

from fastapi import FastAPI

from assistant.api import create_app
from assistant.config import Settings, get_settings
from assistant.graph import Assistant
from assistant.llm import GeminiModel
from assistant.models import CrossEncoderReranker, E5Embedder
from assistant.retrieval import Retriever
from assistant.store import Store


def build_retriever(settings: Settings) -> tuple[Retriever, Store]:
    store = Store(settings.database_url)
    embedder = E5Embedder(settings)
    Thread(target=embedder.load, daemon=True).start()
    return Retriever(store, embedder, CrossEncoderReranker(settings.reranker_model), settings), store


def build_assistant(settings: Settings) -> tuple[Assistant, Store]:
    model = GeminiModel(settings)
    retriever, store = build_retriever(settings)
    return Assistant(model, retriever), store


def web_app() -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    return create_app(build_assistant, get_settings())

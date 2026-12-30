import json
import logging
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable, Iterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from assistant.config import Settings, get_settings
from assistant.graph import Assistant
from assistant.schemas import Answer, Turn
from assistant.store import Store

log = logging.getLogger(__name__)

STAGES = {
    "plan": "Searching the official sources",
    "retrieve": "Reading the best matches",
    "draft": "Checking every quote against its source",
}


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    history: list[Turn] = Field(default=[], max_length=10)


class HourlyLimit:
    def __init__(self, limit: int, clock: Callable[[], float] = time.monotonic):
        self._limit = limit
        self._clock = clock
        self._calls: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = self._clock()
        with self._lock:
            calls = self._calls[key]
            while calls and now - calls[0] >= 3600:
                calls.popleft()
            if len(calls) >= self._limit:
                return False
            calls.append(now)
            return True


def create_app(build: Callable[[Settings], tuple[Assistant, Store]], settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    limit = HourlyLimit(settings.questions_per_hour)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.assistant, app.state.store = build(settings)
        yield
        app.state.store.close()

    app = FastAPI(title="Italy Student Assistant", lifespan=lifespan)

    def check_limit(request: Request) -> None:
        if not limit.allow(request.client.host if request.client else "unknown"):
            raise HTTPException(429, "Too many questions this hour. Please try again later.")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(Path(__file__).with_name("web") / "index.html")

    @app.get("/api/health")
    def health() -> dict:
        documents = app.state.store.documents()
        if not documents:
            raise HTTPException(503, "The index is empty")
        return {"status": "ok", "documents": len(documents), "chunks": sum(d["chunks"] for d in documents)}

    @app.get("/api/sources")
    def sources() -> list[dict]:
        return app.state.store.documents()

    @app.post("/api/ask", dependencies=[Depends(check_limit)])
    def ask(body: AskRequest) -> Answer:
        try:
            return app.state.assistant.ask(body.question, body.history)
        except Exception as exc:
            log.exception("Question failed")
            raise HTTPException(503, "The assistant is unavailable right now") from exc

    @app.post("/api/ask/stream", dependencies=[Depends(check_limit)])
    def ask_stream(body: AskRequest) -> StreamingResponse:
        def events() -> Iterator[str]:
            started = time.perf_counter()
            try:
                for node, values in app.state.assistant.stream(body.question, body.history):
                    if "answer" in values:
                        yield event("answer", values["answer"].model_dump(mode="json"))
                    elif node in STAGES:
                        yield event("stage", {"message": STAGES[node]})
            except Exception:
                log.exception("Question failed")
                yield event("error", {"message": "The assistant is unavailable right now"})
            log.info("Answered in %.1fs", time.perf_counter() - started)

        return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    return app


def event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

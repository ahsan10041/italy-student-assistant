import hashlib
import json
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from assistant.config import Settings, get_settings
from assistant.graph import Assistant, State
from assistant.schemas import Answer, Turn
from assistant.store import Store

log = logging.getLogger(__name__)
WEB = Path(__file__).with_name("web")

STAGES = {
    "plan": "Searching the official sources",
    "retrieve": "Reading the best matches",
    "draft": "Checking every quote against its source",
}


BUSY = "Too many questions are coming in right now. Please try again in a minute."


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    history: list[Turn] = Field(default=[], max_length=10)


def client_id(request: Request, behind_vercel: bool) -> str:
    """A hash, so the database never holds an IP address. Vercel sets x-real-ip itself."""
    address = request.client.host if request.client else ""
    if behind_vercel:
        address = request.headers.get("x-real-ip", address)
    return hashlib.sha256(address.encode()).hexdigest()


def create_app(build: Callable[[Settings], tuple[Assistant, Store]], settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.assistant, app.state.store = build(settings)
        yield
        app.state.store.close()

    app = FastAPI(title="Italy Student Assistant", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=WEB), name="static")

    def check_limit(request: Request) -> None:
        client = client_id(request, settings.vercel)
        if not app.state.store.record_question(client, settings.questions_per_hour, settings.questions_per_day):
            raise HTTPException(429, "The demo has reached its question limit. Please try again later.")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(WEB / "index.html")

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
            raise HTTPException(503, BUSY) from exc

    @app.post("/api/ask/stream", dependencies=[Depends(check_limit)])
    def ask_stream(body: AskRequest) -> StreamingResponse:
        def events() -> Iterator[str]:
            started = time.perf_counter()
            try:
                for node, values in app.state.assistant.stream(body.question, body.history):
                    if "answer" in values:
                        yield event("answer", values["answer"].model_dump(mode="json"))
                    elif node in STAGES:
                        yield event("stage", {"message": STAGES[node]} | details(values))
            except Exception:
                log.exception("Question failed")
                yield event("error", {"message": BUSY})
            log.info("Answered in %.1fs", time.perf_counter() - started)

        return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    return app


def event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def details(values: State) -> dict:
    """What the step produced, so the page can show how an answer was found."""
    if "plan" in values:
        return {"queries": [values["plan"].query_it, values["plan"].query_en]}
    if "passages" in values:
        return {"passages": [p.model_dump(include={"publisher", "title", "page"}) for p in values["passages"]]}
    if "draft" in values:
        return {"drafted": len(values["draft"].statements)}
    return {}

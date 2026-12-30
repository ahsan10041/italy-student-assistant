import logging
import sys
from pathlib import Path
from typing import Annotated

import typer

from assistant.config import get_settings

app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False)


@app.callback()
def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stderr)
    for name in ("httpx", "google_genai", "sentence_transformers"):
        logging.getLogger(name).setLevel(logging.WARNING)


@app.command()
def ingest() -> None:
    """Fetch the sources and refresh the index."""
    from assistant.fetching import Fetcher, load_sources
    from assistant.ingestion import ingest as run
    from assistant.models import GeminiEmbedder
    from assistant.store import Store

    settings = get_settings()
    store = Store(settings.database_url)
    report = run(load_sources(), store, GeminiEmbedder(settings), Fetcher(), settings)
    typer.echo(f"Updated: {report.updated}\nUnchanged: {report.unchanged}\nFailed: {report.failed}")
    if not store.documents():
        raise typer.Exit(1)


@app.command()
def ask(question: str) -> None:
    """Answer one question in the terminal."""
    from assistant.runtime import build_assistant

    assistant, _ = build_assistant(get_settings())
    answer = assistant.ask(question)
    typer.echo(answer.message or "")
    for statement in answer.statements:
        typer.echo(f"{statement.text} {''.join(f'[{n}]' for n in statement.citations)}")
    for citation in answer.citations:
        page = f", page {citation.page}" if citation.page else ""
        typer.echo(f"[{citation.number}] {citation.publisher}, {citation.title}{page}: {citation.url}")


@app.command()
def serve(host: str = "0.0.0.0", port: int = 8000) -> None:
    """Run the web app and API."""
    import uvicorn

    uvicorn.run("assistant.runtime:web_app", factory=True, host=host, port=port)


@app.command()
def mcp() -> None:
    """Run the MCP server over stdio."""
    from assistant.mcp_server import create_server
    from assistant.runtime import build_retriever

    create_server(*build_retriever(get_settings())).run(transport="stdio")


@app.command()
def evaluate(
    questions: Annotated[Path, typer.Option()] = Path("evals/questions.yaml"),
    output: Annotated[Path, typer.Option()] = Path("evals/results"),
    split: Annotated[str, typer.Option(help="dev, test or all")] = "test",
    answers: Annotated[bool, typer.Option(help="Also generate and grade answers")] = True,
) -> None:
    """Measure retrieval and answer quality on the question set."""
    from assistant.evaluation import run_evaluation

    typer.echo(run_evaluation(get_settings(), questions, output, split, answers))


if __name__ == "__main__":
    app()

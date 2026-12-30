# Italy Student Assistant

Answers questions from international students about Italian bureaucracy: residence permits, health care, tax codes, student work, scholarships and ISEE. You ask in English, it searches official sources, most of them in Italian, and every statement in the answer comes with an exact quote and a link to the page.

If the sources don't contain the answer, it says so.

**Live demo: https://italystudent-guide.vercel.app**

## How it works

```mermaid
flowchart LR
    Q[Question] --> P[Plan: Italian and English queries]
    P --> R[Search the passages]
    R --> D[Draft with quotes]
    D --> V{Quotes and numbers check out?}
    V -- yes --> A[Cited answer]
    V -- no, first time --> P
    V -- no, second time --> N[Not found]
    P -- off topic --> O[Refuse]
```

1. **Ingestion** fetches 10 official pages and PDFs, respects robots.txt, splits them by section or page, and re-embeds only the documents that changed. If a site is down, the last good version stays in the index.
2. **Search** embeds the English question and an Italian query with a multilingual E5 model, which runs inside the app, and finds the closest passages in pgvector. Full-text search, hybrid search with reciprocal rank fusion, and cross-encoder reranking are also built in, so they can be compared on the same questions.
3. **Answering** uses Gemini with structured output, orchestrated as a LangGraph graph.
4. **Verification** is plain code, not another model. A statement is dropped unless its quote really appears in the cited passage and every number in it appears in the cited text. If nothing is left, the assistant searches once more with different queries, then gives up. The one exception is a short definition when you ask what a term means: it is marked as unsourced and may not contain numbers.

There are only a few hundred chunks, so vector search is exact. An HNSW index would add approximation without a useful speedup at this size.

## Evaluation

`evals/questions.yaml` has 48 questions, 10 of which the sources can't answer. Settings are chosen on the 12 development questions, and the other 36 are kept for the score below (30 December 2026, `gemini-3.1-flash-lite` for answers and grading).

| Held-out questions | Result |
|---|---|
| Answerable, answered correctly | 18 of 28 (64%, 95% CI 46% to 79%) |
| Not covered by the sources, refused | 8 of 8 (95% CI 68% to 100%) |

| Search | Right passage in the top 6 |
|---|---|
| Keyword | 7 of 28 |
| Vector (used) | 21 of 28 |
| Hybrid | 18 of 28 |
| Hybrid with reranking | 22 of 28 |

Vector search was the best on the development questions, and reranking needs PyTorch, which is too large for the demo host.

The weak spot is the DiSCo scholarship call, a long PDF with many similar amounts and deadlines. A quote check proves that a figure is in the source, not that it is the right figure for the question. In three of the ten misses the assistant gave the wrong threshold, amount or deadline from that document. Every miss is listed in `evals/results/test.md`.

Run it again with the **Evaluate** workflow or `assistant evaluate --split dev`.

## Run it

You need Docker and a free [Gemini API key](https://aistudio.google.com/apikey).

```bash
cp .env.example .env   # add your key
docker compose up --build
```

Open http://localhost:8000. The first start builds the index.

| Endpoint | |
|---|---|
| `POST /api/ask` | Answer as JSON |
| `POST /api/ask/stream` | Progress and answer as server-sent events |
| `GET /api/sources` | Indexed documents and when they were last checked |
| `GET /api/health` | Index status |

Set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` to trace every step in LangSmith.

### Use it from another assistant

The search is also an MCP server, so any MCP client can use the same sources:

```json
{
  "mcpServers": {
    "italy-student-assistant": {
      "command": "docker",
      "args": ["compose", "run", "--rm", "-T", "app", "assistant", "mcp"],
      "cwd": "/path/to/italy-student-assistant"
    }
  }
}
```

## Deployment

The live demo runs on Vercel with a Neon Postgres database. `main.py` is the entry point and `vercel.json` holds the settings. Set `DATABASE_URL` and `GEMINI_API_KEY` in Vercel and as GitHub Actions secrets, then run the **Refresh the live index** workflow, which also runs every Monday. Questions are limited per visitor and per day.

## Development

```bash
pip install -e ".[dev]"
docker compose up -d db
export TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/postgres
pytest
```

The tests use a real Postgres and small stand-ins for the models, so they need no API key.

## Limits

- The sources are a small, hand-picked set. Local rules in other cities and universities are mostly missing.
- The Polizia di Stato site blocks automated access, so its pages are not included.
- This is not legal advice. Rules change, so open the linked source before acting on an answer.

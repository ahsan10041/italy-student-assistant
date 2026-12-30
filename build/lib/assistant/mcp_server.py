from mcp.server import MCPServer

from assistant.retrieval import Query, Retriever
from assistant.store import Store


def create_server(retriever: Retriever, store: Store) -> MCPServer:
    server = MCPServer(
        "italy-student-assistant",
        instructions="Search official Italian sources for international students and cite the passages.",
    )

    @server.tool()
    def search_official_sources(question: str, query_it: str, query_en: str) -> list[dict]:
        """Find passages about permits, health care, tax codes, student work, scholarships and enrolment.

        Pass the full question, an Italian query with the official terms, and an English query.
        """
        fields = {"publisher", "title", "url", "page", "heading", "content", "fetched_at"}
        passages = retriever.search(Query(question, query_it, query_en))
        return [p.model_dump(mode="json", include=fields) for p in passages]

    @server.tool()
    def list_sources() -> list[dict]:
        """List the indexed documents and when each one was last fetched."""
        return [{**d, "fetched_at": d["fetched_at"].isoformat()} for d in store.documents()]

    return server

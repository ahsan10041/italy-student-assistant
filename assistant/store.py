from pathlib import Path

import numpy as np
import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import class_row, dict_row
from psycopg_pool import ConnectionPool

from assistant.schemas import Chunk, Language, Passage, Source

SEARCH_CONFIG: dict[Language, str] = {"it": "italian", "en": "english"}

PASSAGE_COLUMNS = """
    c.id AS chunk_id, c.document_id, d.title, d.publisher, d.url, d.language, d.fetched_at,
    c.heading, c.page, c.content
"""


class Store:
    def __init__(self, database_url: str):
        with psycopg.connect(database_url, autocommit=True) as connection:
            connection.execute(Path(__file__).with_name("schema.sql").read_text())
        self._pool = ConnectionPool(
            database_url,
            min_size=1,
            max_size=8,
            configure=register_vector,
            check=ConnectionPool.check_connection,
            kwargs={"prepare_threshold": None},
            open=True,
        )

    def close(self) -> None:
        self._pool.close()

    def fingerprint(self, document_id: str) -> str | None:
        with self._pool.connection() as connection:
            row = connection.execute("SELECT fingerprint FROM documents WHERE id = %s", (document_id,)).fetchone()
        return row[0] if row else None

    def touch(self, document_id: str) -> None:
        with self._pool.connection() as connection:
            connection.execute("UPDATE documents SET fetched_at = now() WHERE id = %s", (document_id,))

    def replace_document(
        self, source: Source, fingerprint: str, model: str, chunks: list[Chunk], embeddings: list[list[float]]
    ) -> None:
        config = SEARCH_CONFIG[source.language]
        with self._pool.connection() as connection, connection.cursor() as cursor:
            cursor.execute("DELETE FROM documents WHERE id = %s", (source.id,))
            cursor.execute(
                "INSERT INTO documents (id, title, publisher, url, language, fingerprint, embedded_by)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (source.id, source.title, source.publisher, str(source.url), source.language, fingerprint, model),
            )
            cursor.executemany(
                "INSERT INTO chunks (document_id, position, heading, page, content, embedding, search)"
                " VALUES (%s, %s, %s, %s, %s, %s,"
                " setweight(to_tsvector(%s::regconfig, %s), 'A') || to_tsvector(%s::regconfig, %s))",
                [
                    (
                        source.id, c.position, c.heading, c.page, c.content, np.array(e),
                        config, c.heading, config, c.content,
                    )
                    for c, e in zip(chunks, embeddings, strict=True)
                ],
            )  # fmt: skip

    def remove_other_models(self, model: str) -> None:
        """Vectors from different embedding models can't be compared with each other."""
        with self._pool.connection() as connection:
            connection.execute("DELETE FROM documents WHERE embedded_by <> %s", (model,))

    def remove_missing(self, keep: list[str]) -> int:
        with self._pool.connection() as connection:
            return connection.execute("DELETE FROM documents WHERE NOT id = ANY(%s)", (keep,)).rowcount

    def vector_search(self, embedding: list[float], limit: int) -> list[Passage]:
        return self._passages(
            f"SELECT {PASSAGE_COLUMNS}, 1 - (c.embedding <=> %(vector)s) AS score"
            " FROM chunks c JOIN documents d ON d.id = c.document_id"
            " ORDER BY c.embedding <=> %(vector)s, c.id LIMIT %(limit)s",
            {"vector": np.array(embedding), "limit": limit},
        )

    def keyword_search(self, query: str, language: Language, limit: int) -> list[Passage]:
        """Match any query term, in documents of the same language, so stemming works."""
        return self._passages(
            "WITH q AS (SELECT replace(plainto_tsquery(%(config)s::regconfig, %(query)s)::text, '&', '|')"
            "::tsquery AS terms)"
            f" SELECT {PASSAGE_COLUMNS}, ts_rank_cd(c.search, q.terms, 1)::float AS score"
            " FROM q, chunks c JOIN documents d ON d.id = c.document_id"
            " WHERE d.language = %(language)s AND c.search @@ q.terms"
            " ORDER BY score DESC, c.id LIMIT %(limit)s",
            {"config": SEARCH_CONFIG[language], "query": query, "language": language, "limit": limit},
        )

    def all_passages(self) -> list[Passage]:
        return self._passages(
            f"SELECT {PASSAGE_COLUMNS} FROM chunks c JOIN documents d ON d.id = c.document_id"
            " ORDER BY c.document_id, c.position",
            {},
        )

    def documents(self) -> list[dict]:
        with self._pool.connection() as connection, connection.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(
                "SELECT d.id, d.title, d.publisher, d.url, d.language, d.fetched_at, count(c.id) AS chunks"
                " FROM documents d LEFT JOIN chunks c ON c.document_id = d.id GROUP BY d.id ORDER BY d.id"
            ).fetchall()

    def record_question(self, client: str, per_hour: int, per_day: int) -> bool:
        """Count a question, or return False when this client or the whole site is over its limit."""
        with self._pool.connection() as connection:
            connection.execute("LOCK TABLE usage IN EXCLUSIVE MODE")
            connection.execute("DELETE FROM usage WHERE asked_at < now() - interval '1 day'")
            today, by_client = connection.execute(
                "SELECT count(*), count(*) FILTER (WHERE client = %s AND asked_at > now() - interval '1 hour')"
                " FROM usage",
                (client,),
            ).fetchone()
            if today >= per_day or by_client >= per_hour:
                return False
            connection.execute("INSERT INTO usage (client) VALUES (%s)", (client,))
            return True

    def _passages(self, query: str, params: dict) -> list[Passage]:
        with self._pool.connection() as connection, connection.cursor(row_factory=class_row(Passage)) as cursor:
            return cursor.execute(query, params).fetchall()

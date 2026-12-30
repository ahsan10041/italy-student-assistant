CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id           text PRIMARY KEY,
    title        text NOT NULL,
    publisher    text NOT NULL,
    url          text NOT NULL,
    language     text NOT NULL CHECK (language IN ('it', 'en')),
    fingerprint  text NOT NULL,
    embedded_by  text NOT NULL,
    fetched_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS chunks (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id  text NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    position     integer NOT NULL,
    heading      text NOT NULL,
    page         integer,
    content      text NOT NULL,
    embedding    vector NOT NULL,
    search       tsvector NOT NULL,
    UNIQUE (document_id, position)
);

-- Older indexes fixed the vector size, which depends on the embedding model.
DO $$
BEGIN
    IF (SELECT atttypmod FROM pg_attribute WHERE attrelid = 'chunks'::regclass AND attname = 'embedding') <> -1 THEN
        ALTER TABLE chunks ALTER COLUMN embedding TYPE vector;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS chunks_search_idx ON chunks USING gin (search);

CREATE TABLE IF NOT EXISTS usage (
    client    text NOT NULL,
    asked_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS usage_asked_at_idx ON usage (asked_at);

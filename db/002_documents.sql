-- WHY THIS FILE EXISTS
-- Stores the shop's policy documents, cut into sections ("chunks"), with an embedding for each one.
-- The ingest script (scripts/ingest_docs.py) runs this file, so it is safe to run many times
-- ("IF NOT EXISTS"). It is a separate file from init.sql because init.sql only runs when the
-- database is created for the first time. Adding changes as new numbered files is how teams
-- change a live database without losing data (these files are called "migrations").

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS doc_chunks (
    id          SERIAL PRIMARY KEY,
    doc_id      TEXT NOT NULL,           -- file name without ".md", e.g. 'returns'
    doc_title   TEXT NOT NULL,           -- e.g. 'Returns policy'
    section     TEXT NOT NULL,           -- e.g. 'Return window'
    content     TEXT NOT NULL,           -- the section's text, shown to the AI and cited
    embedding   vector(384) NOT NULL,    -- the meaning of the text as 384 numbers (bge-small model)
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- WHY AN INDEX: without it, every search compares the question with every chunk. Fine for 40 chunks,
-- far too slow for 4 million. HNSW is the standard fast index for "find the nearest vectors".
-- vector_cosine_ops = compare by angle (cosine), the usual choice for text embeddings.
CREATE INDEX IF NOT EXISTS doc_chunks_embedding_idx
    ON doc_chunks USING hnsw (embedding vector_cosine_ops);

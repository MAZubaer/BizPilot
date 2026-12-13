-- Neon schema for BizPilot, M4 (policy RAG). Safe to run more than once.
-- Run from backend/:  python -m scripts.init_neon
-- Later milestones add the checkpointer, reports and traces.

CREATE EXTENSION IF NOT EXISTS vector;

-- One row per policy section ("chunk"), with its Gemini embedding.
CREATE TABLE IF NOT EXISTS documents (
    id           BIGSERIAL PRIMARY KEY,
    doc_name     TEXT NOT NULL,          -- e.g. 'Procurement Policy'
    section      TEXT NOT NULL,          -- e.g. '3.1', or '3.2a' / '3.2b' for a long section split in two
    title        TEXT NOT NULL,          -- e.g. 'Approval limits'
    content      TEXT NOT NULL,          -- the section text shown to the LLM and the UI
    content_hash TEXT NOT NULL,          -- sha256 of what was embedded: unchanged hash = no re-embedding
    embedding    vector(768) NOT NULL,   -- gemini-embedding-001, 768 dims, normalised to length 1
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT documents_doc_section_key UNIQUE (doc_name, section)
);

-- Cosine-distance index for doc_search (`ORDER BY embedding <=> query`).
CREATE INDEX IF NOT EXISTS documents_embedding_hnsw
    ON documents USING hnsw (embedding vector_cosine_ops);

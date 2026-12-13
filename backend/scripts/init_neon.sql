-- Neon schema for BizPilot. Safe to run more than once.
-- Run from backend/:  python -m scripts.init_neon
-- M4: documents (policy RAG). M5: reports; the LangGraph checkpointer tables are created by
-- init_neon.py with PostgresSaver.setup(). Traces come in M6.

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

-- M5: management reports waiting for (or after) human approval. PLAN.md 6.6.
CREATE TABLE IF NOT EXISTS reports (
    id            TEXT PRIMARY KEY,                 -- e.g. 'rep_3f9a0c1b2d4e'
    session_id    TEXT NOT NULL,
    title         TEXT NOT NULL,
    content_md    TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending', 'approved', 'rejected')),
    decision_note TEXT,                             -- optional note from the approver
    created_at    TIMESTAMPTZ DEFAULT now(),
    decided_at    TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS reports_session_idx ON reports (session_id);

-- M6: shared token pacer (app/pacer.py). One row per LLM call; rows older than 2 minutes are
-- deleted on each insert, so the table stays tiny.
CREATE TABLE IF NOT EXISTS llm_token_usage (
    id         BIGSERIAL PRIMARY KEY,
    provider   TEXT NOT NULL,
    model      TEXT NOT NULL,
    tokens     INT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS llm_token_usage_model_time_idx ON llm_token_usage (provider, model, created_at);

-- M6: one row per graph node, LLM call and tool call of a request (PLAN.md 6.6). Short summaries
-- only: never prompts, keys or full tool results.
CREATE TABLE IF NOT EXISTS traces (
    id             BIGSERIAL PRIMARY KEY,
    session_id     TEXT NOT NULL,
    request_id     TEXT NOT NULL,
    step           INT NOT NULL,          -- order within the request
    kind           TEXT NOT NULL,         -- node | llm | tool
    agent          TEXT NOT NULL,         -- supervisor, data, doc, report, final, run_step, ...
    tool           TEXT,
    input_summary  TEXT,
    output_summary TEXT,
    model          TEXT,
    tokens_in      INT,
    tokens_out     INT,
    tokens_cached  INT,
    latency_ms     INT,
    error          TEXT,
    created_at     TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS traces_request_idx ON traces (request_id, step);

-- M6: per-IP rate limit (app/ratelimit.py). The IP is stored as a SHA-256 hash; rows older
-- than a day are deleted on each insert.
CREATE TABLE IF NOT EXISTS rate_limit_hits (
    id         BIGSERIAL PRIMARY KEY,
    ip_hash    TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS rate_limit_hits_ip_time_idx ON rate_limit_hits (ip_hash, created_at);
CREATE INDEX IF NOT EXISTS rate_limit_hits_time_idx ON rate_limit_hits (created_at);

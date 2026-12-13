"""Integration tests against the real Neon database (marked `neon`).

Skipped when DATABASE_URL / DATABASE_URL_DIRECT are not set (see conftest.py). They make no
embedding or LLM calls: search uses vectors already stored in Neon, and the ingest test uses a
fake embedder inside a transaction that is always rolled back, so nothing is changed.
"""

import dataclasses
import os

import pytest

from app import config
from app.db import connect_neon
from app.policies import load_chunks
from app.tools.doc_search import fetch_sections, search_by_vector
from scripts.ingest_policies import content_hash, ingest

pytestmark = [
    pytest.mark.neon,
    pytest.mark.skipif(not (os.environ.get("DATABASE_URL") and os.environ.get("DATABASE_URL_DIRECT")),
                       reason="DATABASE_URL / DATABASE_URL_DIRECT not set"),
]


def test_schema_exists_with_vector_column_and_unique_key():
    with connect_neon() as conn:
        assert conn.execute("SELECT 1 AS ok FROM pg_extension WHERE extname = 'vector'").fetchone()
        dims = conn.execute("SELECT format_type(atttypid, atttypmod) AS t FROM pg_attribute "
                            "WHERE attrelid = 'documents'::regclass AND attname = 'embedding'").fetchone()
        assert dims["t"] == f"vector({config.EMBEDDING_DIM})"
        unique = conn.execute("SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint "
                              "WHERE conname = 'documents_doc_section_key'").fetchone()
        assert unique["d"] == "UNIQUE (doc_name, section)"


def test_neon_holds_every_policy_section_with_current_hashes():
    chunks = load_chunks()
    with connect_neon() as conn:
        rows = {(r["doc_name"], r["section"]): r["content_hash"]
                for r in conn.execute("SELECT doc_name, section, content_hash FROM documents")}
    assert rows == {(c.doc_name, c.section): content_hash(c) for c in chunks}   # run ingest if this fails


def test_stored_vectors_are_normalised_and_search_finds_the_same_section():
    with connect_neon() as conn:
        row = conn.execute("SELECT embedding::text AS e, vector_norm(embedding) AS n FROM documents "
                           "WHERE doc_name = 'Procurement Policy' AND section = '3.1'").fetchone()
    assert row["n"] == pytest.approx(1.0, abs=1e-4)
    vector = [float(v) for v in row["e"].strip("[]").split(",")]
    hits = search_by_vector(vector)
    assert len(hits) == config.DOC_SEARCH_TOP_K
    assert (hits[0]["doc_name"], hits[0]["section"], hits[0]["title"]) == ("Procurement Policy", "3.1", "Approval limits")
    assert hits[0]["score"] == pytest.approx(1.0, abs=1e-4)
    assert [h["score"] for h in hits] == sorted((h["score"] for h in hits), reverse=True)


def test_ingest_is_idempotent_and_reembeds_only_changed_sections():
    chunks = load_chunks()
    embedded = []

    def fake_embed(texts, task_type):
        embedded.extend(texts)
        return [[1.0] + [0.0] * (config.EMBEDDING_DIM - 1) for _ in texts], (1 if texts else 0)

    with connect_neon(direct=True) as conn, conn.transaction(force_rollback=True):   # never committed
        stats = ingest(conn, chunks, embed=fake_embed)
        assert stats["texts_embedded"] == 0 and stats["embedding_calls"] == 0 and embedded == []

        changed = [dataclasses.replace(chunks[0], content=chunks[0].content + " (edited)"), *chunks[1:]]
        stats = ingest(conn, changed[:-1], embed=fake_embed)   # one edited, one removed
        assert stats["texts_embedded"] == 1 and len(embedded) == 1 and "(edited)" in embedded[0]
        assert stats["deleted"] == [(chunks[-1].doc_name, chunks[-1].section)]
        assert conn.execute("SELECT count(*) AS n FROM documents").fetchone()["n"] == len(chunks) - 1

    with connect_neon() as conn:   # the rollback left Neon as it was
        assert conn.execute("SELECT count(*) AS n FROM documents").fetchone()["n"] == len(chunks)


def test_referenced_sections_are_fetched_by_exact_lookup():
    hits = fetch_sections([("Procurement Policy", "4.1", "7.1"), ("Procurement Policy", "9.9", "7.1")])
    assert [(h["section"], h["title"], h["referenced_by"], h["score"]) for h in hits] == \
        [("4.1", "Three-quotation rule", "7.1", 0.0)]                         # 9.9 does not exist
    assert "2,00,000" in hits[0]["content"]

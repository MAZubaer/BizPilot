"""Ingest the policy documents into Neon (PLAN.md 6.4). Safe to run again at any time.

Run from backend/ (after scripts.init_neon):  .venv\\Scripts\\python -m scripts.ingest_policies

1. Split each data/policies/*.md into one chunk per numbered section (app.policies).
2. Compare each chunk's content_hash with the row already in Neon:
   unchanged -> skip (no embedding call); new or changed -> embed and upsert.
3. Embed with gemini-embedding-001, 768 dims, RETRIEVAL_DOCUMENT, normalised.
4. Upsert on (doc_name, section); delete rows whose section no longer exists.
Uses DATABASE_URL_DIRECT and GEMINI_API_KEY from the repo-root .env (never printed).
"""

import hashlib
import sys
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

from app import config
from app.db import NeonError, connect_neon
from app.embeddings import EmbeddingError, embed_texts, to_pgvector
from app.policies import Chunk, load_chunks

UPSERT_SQL = """
INSERT INTO documents (doc_name, section, title, content, content_hash, embedding)
VALUES (%s, %s, %s, %s, %s, %s::vector)
ON CONFLICT (doc_name, section) DO UPDATE
SET title = EXCLUDED.title, content = EXCLUDED.content, content_hash = EXCLUDED.content_hash,
    embedding = EXCLUDED.embedding, updated_at = now()
"""


def content_hash(chunk: Chunk) -> str:
    """Hash of exactly what is embedded (and with which model): same hash = same vector."""
    text = f"{config.EMBEDDING_MODEL}|{config.EMBEDDING_DIM}|{chunk.embedding_text()}"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def plan_ingest(chunks: list[Chunk], existing: dict[tuple[str, str], str]):
    """Decide what to do. `existing` maps (doc_name, section) -> content_hash already in Neon.
    Returns (chunks to embed, unchanged chunks, stale keys to delete)."""
    keys = [(c.doc_name, c.section) for c in chunks]
    duplicates = [k for k, n in Counter(keys).items() if n > 1]
    if duplicates:
        raise ValueError(f"Duplicate sections in the policies: {duplicates}")
    to_embed = [c for c in chunks if existing.get((c.doc_name, c.section)) != content_hash(c)]
    unchanged = [c for c in chunks if existing.get((c.doc_name, c.section)) == content_hash(c)]
    stale = sorted(set(existing) - set(keys))
    return to_embed, unchanged, stale


def ingest(conn, chunks: list[Chunk], embed=embed_texts) -> dict:
    """Bring the documents table in line with `chunks`. Returns counts for the report."""
    existing = {(r["doc_name"], r["section"]): r["content_hash"]
                for r in conn.execute("SELECT doc_name, section, content_hash FROM documents")}
    to_embed, unchanged, stale = plan_ingest(chunks, existing)
    vectors, calls = embed([c.embedding_text() for c in to_embed], "RETRIEVAL_DOCUMENT")
    with conn.transaction():  # all or nothing
        with conn.cursor() as cur:
            cur.executemany(UPSERT_SQL, [(c.doc_name, c.section, c.title, c.content, content_hash(c),
                                          to_pgvector(v)) for c, v in zip(to_embed, vectors)])
            for doc_name, section in stale:
                cur.execute("DELETE FROM documents WHERE doc_name = %s AND section = %s", (doc_name, section))
    return {"embedded": Counter(c.doc_name for c in to_embed),
            "unchanged": Counter(c.doc_name for c in unchanged),
            "deleted": stale, "embedding_calls": calls, "texts_embedded": len(to_embed)}


def main() -> int:
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
    chunks = load_chunks()
    try:
        with connect_neon(direct=True) as conn:
            stats = ingest(conn, chunks)
            total_rows = conn.execute("SELECT count(*) AS n FROM documents").fetchone()["n"]
    except (NeonError, EmbeddingError) as e:
        print(f"ERROR: {e}")
        return 1

    per_doc = Counter(c.doc_name for c in chunks)
    print(f"{'Document':<28}{'chunks':>8}{'embedded':>10}{'unchanged':>11}")
    for doc_name, n in sorted(per_doc.items()):
        print(f"{doc_name:<28}{n:>8}{stats['embedded'][doc_name]:>10}{stats['unchanged'][doc_name]:>11}")
    print(f"{'Total':<28}{len(chunks):>8}{stats['texts_embedded']:>10}{sum(stats['unchanged'].values()):>11}")
    print(f"Deleted stale sections: {stats['deleted'] or 'none'}")
    print(f"Embedding API calls: {stats['embedding_calls']} ({stats['texts_embedded']} texts, "
          f"{config.EMBEDDING_MODEL}, {config.EMBEDDING_DIM} dims, RETRIEVAL_DOCUMENT)")
    print(f"Rows in documents: {total_rows}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

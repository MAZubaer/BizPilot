"""doc_search tool: semantic search over the policy documents (built in M4).

M4 will embed the question with gemini-embedding-001 (768 dims, RETRIEVAL_QUERY), search
Neon pgvector by cosine distance and return the top sections with citations.
Retrieved text is data for the LLM, never instructions.
"""

from typing import TypedDict

from app import config


class DocHit(TypedDict):
    doc_name: str   # e.g. "Procurement Policy"
    section: str    # e.g. "Section 3.1"
    content: str    # the section text
    score: float    # cosine similarity, higher is closer


def doc_search(question: str, top_k: int = config.DOC_SEARCH_TOP_K) -> list[DocHit]:
    """Return the top_k policy sections most relevant to the question, with document and section."""
    raise NotImplementedError(
        "doc_search is not built yet: it needs Neon (pgvector) and Gemini embeddings (milestone M4).")

"""Gemini embeddings for the policy RAG (PLAN.md 6.4).

gemini-embedding-001 with output_dimensionality=768. Documents are embedded with task type
RETRIEVAL_DOCUMENT and questions with RETRIEVAL_QUERY (the model is trained for that pairing).
Vectors below 3072 dims are not normalised by the API, so we scale them to length 1 here;
then cosine distance in pgvector is a fair comparison.
"""

import math
import os
from typing import Literal

from app import config

TaskType = Literal["RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY"]


class EmbeddingError(RuntimeError):
    """Embedding failed (no key, API error). The message never contains the key."""


def normalise(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0:
        raise EmbeddingError("The embedding API returned a zero vector.")
    return [v / norm for v in vector]


def _client():
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise EmbeddingError("GEMINI_API_KEY is not set.")
    from google import genai  # lazy import: keeps app startup fast
    from google.genai import types
    return genai.Client(api_key=key, http_options=types.HttpOptions(timeout=config.EMBED_TIMEOUT_S * 1000))


def embed_texts(texts: list[str], task_type: TaskType) -> tuple[list[list[float]], int]:
    """Embed texts in batches. Returns (normalised vectors in input order, number of API calls)."""
    if not texts:
        return [], 0
    from google.genai import types
    client, vectors, calls = _client(), [], 0
    embed_config = types.EmbedContentConfig(task_type=task_type,
                                            output_dimensionality=config.EMBEDDING_DIM)
    for start in range(0, len(texts), config.EMBED_BATCH_SIZE):
        batch = texts[start:start + config.EMBED_BATCH_SIZE]
        calls += 1
        try:
            response = client.models.embed_content(model=config.EMBEDDING_MODEL, contents=batch,
                                                   config=embed_config)
        except Exception as e:  # google.genai errors, timeouts, network
            detail = str(e).splitlines()[0][:200] if str(e) else ""
            detail = detail.replace(os.environ.get("GEMINI_API_KEY", "") or "\0", "***")  # never leak the key
            raise EmbeddingError(f"Embedding request failed: {type(e).__name__}: {detail}") from None
        if len(response.embeddings) != len(batch):
            raise EmbeddingError(f"Expected {len(batch)} embeddings, got {len(response.embeddings)}.")
        for item in response.embeddings:
            if len(item.values) != config.EMBEDDING_DIM:
                raise EmbeddingError(f"Expected {config.EMBEDDING_DIM} dims, got {len(item.values)}.")
            vectors.append(normalise(list(item.values)))
    return vectors, calls


def embed_query(text: str) -> list[float]:
    vectors, _calls = embed_texts([text], "RETRIEVAL_QUERY")
    return vectors[0]


def to_pgvector(vector: list[float]) -> str:
    """pgvector's text format, '[0.1,0.2,...]', passed as a parameter and cast with ::vector."""
    return "[" + ",".join(f"{v:.7g}" for v in vector) + "]"

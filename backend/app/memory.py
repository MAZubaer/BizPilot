"""Conversation memory: LangGraph's Postgres checkpointer on Neon (PLAN.md 6.5).

- One checkpoint thread per chat session (thread_id = session_id). The graph's state after
  every node is saved there, so a request can pause for approval and be resumed later by a
  new process: the state comes only from Neon.
- DATABASE_URL_DIRECT (non-pooled), opened with autocommit=True, row_factory=dict_row and
  prepare_threshold=None (see app.db.connect_neon). One connection per request, no pool.
- Strict deserialisation: only plain data and LangGraph/LangChain's own safe types may be
  loaded from a checkpoint, so a tampered row cannot make Python import and run anything.
- setup() creates the checkpoint tables; it runs from scripts/init_neon.py, not per request.
"""

from contextlib import contextmanager
from typing import Iterator

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from app.db import connect_neon


def strict_serializer() -> JsonPlusSerializer:
    return JsonPlusSerializer(allowed_msgpack_modules=None)   # None = built-in safe allowlist only


@contextmanager
def open_checkpointer() -> Iterator[PostgresSaver]:
    """`with open_checkpointer() as saver:` one Neon connection for the length of a request."""
    with connect_neon(direct=True) as conn:
        yield PostgresSaver(conn, serde=strict_serializer())

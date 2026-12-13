"""Request tracing (PLAN.md 6.6): every graph node, LLM call and tool call of one request.

- Code anywhere in a request calls tracing.emit(agent, kind=..., ...). Without an active tracer
  (tests, scripts) it does nothing.
- The active Tracer lives in a context variable, which LangGraph nodes and the worker thread of
  the API request inherit (like llm.request_scope).
- The SSE endpoint streams each row live (event: trace) and writes all rows to the Neon `traces`
  table when the request ends.
- Rows hold short summaries only: never prompts, API keys or full tool results.
"""

import json
import logging
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Callable

import psycopg

from app import config
from app.db import NeonError, connect_neon

log = logging.getLogger(__name__)

COLUMNS = ("session_id", "request_id", "step", "kind", "agent", "tool", "input_summary", "output_summary",
           "model", "tokens_in", "tokens_out", "tokens_cached", "latency_ms", "error")
INSERT_SQL = f"INSERT INTO traces ({', '.join(COLUMNS)}) VALUES ({', '.join(['%s'] * len(COLUMNS))})"
SELECT_SQL = (f"SELECT {', '.join(COLUMNS)}, created_at FROM traces WHERE request_id = %s "
              "ORDER BY step LIMIT 500")


def summary(value, limit: int = config.TRACE_SUMMARY_CHARS) -> str | None:
    """A short one-line text for a trace column."""
    if value is None:
        return None
    text = value if isinstance(value, str) else json.dumps(value, default=str, separators=(",", ":"))
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 3] + "..."


class Tracer:
    """Collects the trace rows of one request and passes each one to `on_event` (the SSE stream)."""

    def __init__(self, session_id: str, request_id: str, on_event: Callable[[dict], None] | None = None):
        self.session_id, self.request_id, self.on_event = session_id, request_id, on_event
        self.rows: list[dict] = []
        self._lock = threading.Lock()

    def add(self, agent: str, kind: str = "node", tool: str | None = None, model: str | None = None,
            tokens_in: int = 0, tokens_out: int = 0, tokens_cached: int = 0, latency_ms: int = 0,
            input_summary=None, output_summary=None, error: str | None = None) -> dict:
        with self._lock:
            row = {"session_id": self.session_id, "request_id": self.request_id, "step": len(self.rows) + 1,
                   "kind": kind, "agent": agent, "tool": tool, "input_summary": summary(input_summary),
                   "output_summary": summary(output_summary), "model": model, "tokens_in": tokens_in,
                   "tokens_out": tokens_out, "tokens_cached": tokens_cached, "latency_ms": latency_ms,
                   "error": summary(error)}
            self.rows.append(row)
        if self.on_event:
            try:
                self.on_event(row)
            except RuntimeError:   # the stream already ended (e.g. request timeout): keep the row only
                pass
        return row

    @property
    def total_tokens(self) -> int:
        return sum(r["tokens_in"] + r["tokens_out"] for r in self.rows if r["kind"] == "llm")


_current: ContextVar[Tracer | None] = ContextVar("tracer", default=None)


@contextmanager
def active(tracer: Tracer):
    token = _current.set(tracer)
    try:
        yield tracer
    finally:
        _current.reset(token)


def emit(agent: str, **fields) -> None:
    """Add a trace row to the current request, if there is one."""
    tracer = _current.get()
    if tracer is not None:
        tracer.add(agent, **fields)


def write_traces(tracer: Tracer) -> bool:
    """Store all rows of a request in Neon. A failure is logged, never raised (tracing is optional)."""
    if not tracer.rows:
        return True
    try:
        with connect_neon() as conn, conn.cursor() as cur:
            cur.executemany(INSERT_SQL, [tuple(r[c] for c in COLUMNS) for r in tracer.rows])
        return True
    except (NeonError, psycopg.Error) as e:
        log.warning("Could not write %d trace rows: %s", len(tracer.rows), type(e).__name__)
        return False


def read_traces(request_id: str) -> list[dict]:
    with connect_neon() as conn:
        return conn.execute(SELECT_SQL, (request_id,)).fetchall()

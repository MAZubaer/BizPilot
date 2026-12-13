"""Server-Sent Events for /api/chat and /api/approve (PLAN.md 6.7).

    trace (live, one per node / LLM call / tool call) ... then, after the work:
    chart* -> sources? -> approval? -> token* (the verified answer in small chunks) -> done
    (error replaces the answer when something went wrong)

The answer is only streamed AFTER the graph has finished, so the number and citation checks have
already run: the UI never shows an unchecked answer. What stays unverified is listed in `done`.
The graph runs in a worker thread; the trace rows it produces are passed to this async generator
through a queue. A comment line (": heartbeat") is sent when nothing happened for
SSE_HEARTBEAT_S, and the whole request stops after REQUEST_TIMEOUT_S with a friendly error.
"""

import asyncio
import json
import logging
import re
import time
import uuid
from typing import AsyncIterator, Callable

from app import config, tracing

log = logging.getLogger(__name__)

LLM_DOWN_MARKERS = ("All models failed", "No LLM is available")
LLM_DOWN_MESSAGE = ("The AI service is busy right now (all models are at their free-tier limits). "
                    "Please try again in a minute.")
TIMEOUT_MESSAGE = "This request took too long and was stopped. Please try a narrower question."
UNEXPECTED_MESSAGE = "Something went wrong while answering. Please try again."
TRACE_FIELDS = ("step", "kind", "agent", "tool", "model", "tokens_in", "tokens_out", "tokens_cached",
                "latency_ms", "input_summary", "output_summary", "error")


def sse(event: str, data) -> str:
    """One Server-Sent Event: an `event:` line, one `data:` line of JSON and a blank line."""
    return f"event: {event}\ndata: {json.dumps(data, default=str, separators=(',', ':'))}\n\n"


def chunks(text: str, size: int = config.TOKEN_CHUNK_CHARS) -> list[str]:
    """Split text into pieces of about `size` characters at spaces; joined they give the text back."""
    pieces, buf = [], ""
    for word in re.findall(r"\s*\S+\s*", text):
        if buf and len(buf) + len(word) > size:
            pieces.append(buf)
            buf = ""
        buf += word
    return pieces + [buf] if buf else pieces


def trace_event(row: dict) -> dict:
    return {**{k: row[k] for k in TRACE_FIELDS}, "tokens": row["tokens_in"] + row["tokens_out"]}


def llm_unavailable(out: dict) -> bool:
    """Every LLM failed and no step produced an answer. (If only the final call failed, the
    answer is the joined step answers, already checked, so it is still worth showing.)"""
    down = any(marker in (out.get("error") or "") for marker in LLM_DOWN_MARKERS)
    return down and not any(s["ok"] for s in out.get("steps") or [])


def result_events(out: dict) -> list[str]:
    """The events after the work: error, or charts, sources, approval and the answer as tokens."""
    if out["answer_text"] is None and out.get("error"):          # refused: e.g. a report is waiting
        events = [sse("error", {"message": out["error"], "code": out["status"]})]
        return events + ([sse("approval", out["approval"])] if out.get("approval") else [])
    if llm_unavailable(out):
        return [sse("error", {"message": LLM_DOWN_MESSAGE, "code": "llm_unavailable"})]
    events = [sse("chart", chart) for chart in out["charts"]]
    if out["sources"]:
        events.append(sse("sources", out["sources"]))
    if out["approval"]:
        events.append(sse("approval", out["approval"]))
    events += [sse("token", {"text": piece}) for piece in chunks(out["answer_text"] or "")]
    return events


def done_event(out: dict | None, request_id: str, tracer: tracing.Tracer, start: float) -> str:
    out = out or {}
    report = out.get("report")
    return sse("done", {
        "request_id": request_id, "status": out.get("status", "error"),
        "total_tokens": tracer.total_tokens, "total_ms": round((time.perf_counter() - start) * 1000),
        "unverified_numbers": out.get("unverified_numbers", []),
        "unverified_citations": out.get("unverified_citations", []),
        "report": {k: report[k] for k in ("id", "title", "status")} if report else None,
    })


async def stream_request(session_id: str, run: Callable[[], dict]) -> AsyncIterator[str]:
    """Run `run()` (a graph turn) in a worker thread and stream its events."""
    request_id, start = uuid.uuid4().hex, time.perf_counter()
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()
    tracer = tracing.Tracer(session_id, request_id,
                            on_event=lambda row: loop.call_soon_threadsafe(queue.put_nowait, row))

    def work() -> dict:
        with tracing.active(tracer):
            try:
                return run()
            finally:
                try:
                    loop.call_soon_threadsafe(queue.put_nowait, None)   # "finished"
                except RuntimeError:
                    pass                                                # the stream already ended

    task = asyncio.ensure_future(asyncio.to_thread(work))
    deadline = start + config.REQUEST_TIMEOUT_S
    out, failure = None, None
    while True:
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            failure = TIMEOUT_MESSAGE
            break
        try:
            row = await asyncio.wait_for(queue.get(), timeout=min(config.SSE_HEARTBEAT_S, remaining))
        except asyncio.TimeoutError:
            yield ": heartbeat\n\n"
            continue
        if row is None:
            break
        yield sse("trace", trace_event(row))

    if failure is None:
        try:
            out = await task
        except Exception:   # never send a stack trace to the client; keep it in the server log
            log.exception("Request %s failed", request_id)
            failure = UNEXPECTED_MESSAGE
    if failure:
        yield sse("error", {"message": failure, "code": "timeout" if failure == TIMEOUT_MESSAGE else "internal"})
    else:
        for event in result_events(out):
            yield event
    await asyncio.to_thread(tracing.write_traces, tracer)   # before `done`, so /api/traces has them
    yield done_event(out, request_id, tracer, start)

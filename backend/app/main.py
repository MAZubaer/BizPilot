"""BizPilot backend entry point (FastAPI).

On Vercel this is the "backend" service: vercel.json sets root "backend/" and
entrypoint "app.main:app", and rewrites /api/* here. The service receives the
full path, so every route below starts with /api.

Run locally (from backend/):  uvicorn app.main:app --reload --port 8000

M0 smoke-test endpoints:
  GET /api/health      -> liveness only, no LLM or DB call (cheap, safe to poll)
  GET /api/health/llm  -> imports langgraph + pandas and makes one tiny Groq call
  GET /api/sse-test    -> proves Server-Sent Events stream through Vercel unbuffered
"""

import asyncio
import json
import os
import time

import pandas as pd
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from groq import Groq
from langgraph.graph import StateGraph  # noqa: F401  (imported only to prove it installs and loads)

from app import config

app = FastAPI(title="BizPilot API")


@app.get("/api/health")
def health() -> dict:
    """Liveness check. Never calls the LLM or a database, so it costs nothing."""
    return {"status": "ok"}


def ping_groq() -> None:
    """Make one tiny Groq call. Raises on any failure (missing key, 401, 429, timeout...)."""
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not set")
    client = Groq(api_key=api_key, timeout=config.LLM_TIMEOUT_S, max_retries=0)
    client.chat.completions.create(
        model=config.HEALTH_MODEL,
        messages=[{"role": "user", "content": "Reply with the word OK."}],
        max_completion_tokens=config.HEALTH_MAX_TOKENS,
        reasoning_effort="low",  # gpt-oss is a reasoning model; keep thinking short
    )


@app.get("/api/health/llm")
def health_llm() -> dict:
    """Check the AI stack: pandas works and Groq answers. Uses a little LLM quota."""
    pd.DataFrame({"ok": [1]})  # a broken pandas install fails here, not later

    start = time.perf_counter()
    try:
        ping_groq()
        groq_ok, error = True, None
    except Exception as exc:  # report the failure instead of crashing
        groq_ok, error = False, f"{type(exc).__name__}: {exc}"[:300]
    latency_ms = round((time.perf_counter() - start) * 1000)

    body = {
        "status": "ok" if groq_ok else "degraded",
        "groq_ok": groq_ok,
        "model": config.HEALTH_MODEL,
        "latency_ms": latency_ms,
    }
    if error:
        body["error"] = error
    return body


async def _sse_events():
    """Yield SSE_TEST_EVENTS events, one per interval, in the text/event-stream format."""
    for n in range(1, config.SSE_TEST_EVENTS + 1):
        payload = {"n": n, "of": config.SSE_TEST_EVENTS, "server_time": time.time()}
        # One SSE event = "event:" line + "data:" line + a blank line.
        yield f"event: tick\ndata: {json.dumps(payload)}\n\n"
        if n < config.SSE_TEST_EVENTS:
            await asyncio.sleep(config.SSE_TEST_INTERVAL_S)


@app.get("/api/sse-test")
def sse_test() -> StreamingResponse:
    return StreamingResponse(
        _sse_events(),
        media_type="text/event-stream",
        headers={
            # no-transform stops proxies (incl. the Next.js dev proxy) from gzipping,
            # which would buffer the stream until it ends.
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )

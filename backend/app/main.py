"""BizPilot backend entry point (FastAPI).

On Vercel this is the "backend" service: vercel.json sets root "backend/" and
entrypoint "app.main:app", and rewrites /api/* here. The service receives the
full path, so every route below starts with /api.

Run locally (from backend/):  uvicorn app.main:app --reload --port 8000

Endpoints (PLAN.md 6.7):
  GET  /api/health        liveness only, no LLM or DB call (cheap, safe to poll)
  GET  /api/health/llm    imports langgraph + pandas and makes one tiny Groq call
  GET  /api/sse-test      M0: proves Server-Sent Events stream through Vercel unbuffered
  POST /api/chat          {session_id, message} -> SSE (app/streaming.py)
  POST /api/approve       {session_id, report_id, decision, note?} -> resumes the graph, same SSE
  GET  /api/traces        ?request_id= -> the trace rows of one request
  GET  /api/reports/{id}  a report's markdown and status
  GET  /api/samples       the sample questions for the empty screen
  GET  /api/kpis          home-screen numbers from nobo.db (no LLM; cached, app/kpis.py)
  POST /api/mcp           the MCP server's read-only tools over Streamable HTTP (mcp_server/remote.py),
                          Bearer MCP_TOKEN, own rate limit; its session manager runs in the lifespan
Guardrails here: request validation (message length, id formats) and the per-IP rate limit.
"""

import asyncio
import json
from contextlib import asynccontextmanager
import os
import sqlite3
import time
from typing import Literal

import pandas as pd
import psycopg
from fastapi import FastAPI, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from groq import Groq
from pydantic import BaseModel, Field, field_validator

from app import config, graph, kpis, ratelimit, tracing
from app.db import NeonError
from app.streaming import stream_request
from app.tools.common import ToolError
from app.tools.reports import get_report
from mcp_server import remote as mcp_remote


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Starts the MCP session manager (the SDK needs its task group running; Vercel runs this)."""
    async with mcp_remote.running():
        yield


app = FastAPI(title="BizPilot API", lifespan=lifespan)
# A plain Route (not a Mount), so /api/mcp answers without a redirect to /api/mcp/. POST only: in
# stateless mode a GET stream could never carry a message and would hold a Vercel function open
# until its time limit, so GET and DELETE get 405 (allowed by the MCP spec).
app.add_route(config.MCP_PATH, mcp_remote.McpEndpoint(), methods=["POST"])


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


# no-transform stops proxies (incl. the Next.js dev proxy) from gzipping, which would buffer
# the stream until it ends.
SSE_HEADERS = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"}


@app.get("/api/sse-test")
def sse_test() -> StreamingResponse:
    return StreamingResponse(_sse_events(), media_type="text/event-stream", headers=SSE_HEADERS)


# ----------------------------------------------------------------------------- M6: chat API

class ChatRequest(BaseModel):
    session_id: str = Field(pattern=config.SESSION_ID_PATTERN)
    message: str = Field(max_length=config.MAX_MESSAGE_CHARS)

    @field_validator("message")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("the message is empty")
        return value.strip()


class ApproveRequest(BaseModel):
    session_id: str = Field(pattern=config.SESSION_ID_PATTERN)
    report_id: str = Field(pattern=config.REPORT_ID_PATTERN)
    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=500)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """A short, readable 422 instead of FastAPI's full error list."""
    first = exc.errors()[0]
    field = ".".join(str(part) for part in first["loc"] if part not in ("body", "query", "path"))
    return JSONResponse({"error": f"Invalid {field or 'request'}: {first['msg']}"}, status_code=422)


def rate_limited(request: Request) -> JSONResponse | None:
    message = ratelimit.check_and_count(ratelimit.client_ip(request))
    return JSONResponse({"error": message}, status_code=429) if message else None


@app.post("/api/chat", response_model=None)
def chat(body: ChatRequest, request: Request) -> StreamingResponse | JSONResponse:
    if limited := rate_limited(request):
        return limited
    run = lambda: graph.run_turn(body.session_id, message=body.message)   # noqa: E731
    return StreamingResponse(stream_request(body.session_id, run), media_type="text/event-stream",
                             headers=SSE_HEADERS)


@app.post("/api/approve", response_model=None)
def approve(body: ApproveRequest, request: Request) -> StreamingResponse | JSONResponse:
    if limited := rate_limited(request):
        return limited
    resume = {"decision": body.decision, "note": body.note}
    run = lambda: graph.run_turn(body.session_id, resume=resume, report_id=body.report_id)   # noqa: E731
    return StreamingResponse(stream_request(body.session_id, run), media_type="text/event-stream",
                             headers=SSE_HEADERS)


@app.get("/api/traces", response_model=None)
def traces(request_id: str = Query(pattern=config.REQUEST_ID_PATTERN)) -> dict | JSONResponse:
    try:
        rows = tracing.read_traces(request_id)
    except (NeonError, psycopg.Error):
        return JSONResponse({"error": "Traces are unavailable right now."}, status_code=503)
    return {"request_id": request_id, "traces": rows}


@app.get("/api/reports/{report_id}", response_model=None)
def report(report_id: str = Path(pattern=config.REPORT_ID_PATTERN)) -> dict | JSONResponse:
    try:
        row = get_report(report_id)
    except ToolError:
        return JSONResponse({"error": "Reports are unavailable right now."}, status_code=503)
    if row is None:
        return JSONResponse({"error": "Report not found."}, status_code=404)
    return row


@app.get("/api/samples")
def samples() -> dict:
    return {"questions": config.SAMPLE_QUESTIONS}


@app.get("/api/kpis", response_model=None)
def kpis_endpoint() -> dict | JSONResponse:
    """Home-screen numbers from nobo.db (no LLM, computed once and cached; see app/kpis.py)."""
    try:
        return kpis.compute_kpis()
    except (ToolError, sqlite3.Error, OSError):   # e.g. nobo.db missing; not cached, so it retries
        return JSONResponse({"error": "The dashboard numbers are unavailable right now."}, status_code=503)

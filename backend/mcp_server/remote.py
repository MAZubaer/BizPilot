"""BizPilot's MCP tools over Streamable HTTP at /api/mcp (PLAN.md 15), for remote MCP clients such as
a claude.ai custom connector or Claude Code. The stdio server (mcp_server/server.py) keeps working.

- Same tools: this serves the MCPServer object from mcp_server/server.py, so the tools, their guards
  and their model-sized results are exactly the stdio server's. Only the transport differs.
- Stateless + JSON responses (MCP Python SDK 2.x: stateless_http=True, json_response=True): every POST
  is answered on its own as application/json, with no Mcp-Session-Id and nothing kept in memory
  between requests, so any Vercel instance can answer any request.
- The SDK's session manager needs a running task group: app/main.py's lifespan enters running().
  A session manager can run only once, so each app start (and each test client) builds a new one.
- In front of the SDK app, McpEndpoint checks, in this order:
  1. the token: "Authorization: Bearer <MCP_TOKEN>", compared in constant time. Missing or wrong
     -> 401. MCP_TOKEN not set (or shorter than MCP_TOKEN_MIN_CHARS) -> 503, the endpoint is off.
     The token is never logged or echoed.
  2. the size: a body over MCP_MAX_BODY_BYTES -> 413.
  3. the rate limit: every tools/call counts against the per-IP limit in Neon (its own "mcp"
     bucket, MCP_RATE_LIMIT_*) -> 429 when over. initialize and tools/list are free (no DB, no LLM).
- Host checking (the SDK's DNS-rebinding protection) is off. It protects unauthenticated servers on
  localhost; this one is public, behind Vercel, and every request must carry the token.
"""

import hashlib
import hmac
import json
import logging
import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

import anyio
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import config, ratelimit
from mcp_server.server import mcp

log = logging.getLogger(__name__)
_sdk_app: ASGIApp | None = None   # set while running() is active


@asynccontextmanager
async def running() -> AsyncIterator[None]:
    """Build the SDK's Streamable HTTP app (with a new session manager) and run it."""
    global _sdk_app
    sdk_app = mcp.streamable_http_app(
        streamable_http_path=config.MCP_PATH,    # McpEndpoint passes the full path through
        stateless_http=True,
        json_response=True,
        max_request_body_size=config.MCP_MAX_BODY_BYTES,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    async with mcp.session_manager.run():
        _sdk_app = sdk_app
        try:
            yield
        finally:
            _sdk_app = None


def _digest(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()   # same length for any input: no length leak


def auth_error(request: Request) -> Response | None:
    """None if the request carries the right bearer token, else the response to send."""
    token = os.environ.get("MCP_TOKEN", "")
    if len(token) < config.MCP_TOKEN_MIN_CHARS:
        return JSONResponse({"error": "The MCP endpoint is not configured."}, status_code=503)
    scheme, _, sent = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and hmac.compare_digest(_digest(sent.strip()), _digest(token)):
        return None
    challenge = 'Bearer realm="BizPilot MCP"' + (', error="invalid_token"' if sent else "")
    return JSONResponse({"error": "Missing or invalid bearer token."}, status_code=401,
                        headers={"WWW-Authenticate": challenge})


async def read_body(receive: Receive) -> bytes | None:
    """The whole request body, or None if it is larger than MCP_MAX_BODY_BYTES."""
    body = b""
    while True:
        message = await receive()
        if message["type"] != "http.request":   # the client went away
            return body
        body += message.get("body", b"")
        if len(body) > config.MCP_MAX_BODY_BYTES:
            return None
        if not message.get("more_body"):
            return body


def is_tool_call(body: bytes) -> bool:
    """True if the JSON-RPC message calls a tool (MCP has had no batches since 2025-06-18)."""
    try:
        message = json.loads(body)
    except ValueError:
        return False   # the SDK answers it with a parse error
    return isinstance(message, dict) and message.get("method") == "tools/call"


def replay(body: bytes, receive: Receive) -> Receive:
    """A receive() that gives the already-read body once, then waits for the client as usual."""
    sent = False

    async def again() -> Message:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return again


class McpEndpoint:
    """ASGI endpoint for /api/mcp: token, size and rate-limit checks, then the SDK's app."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope)
        response = auth_error(request)
        body = b""
        if response is None:
            body = await read_body(receive)
            if body is None:
                response = JSONResponse({"error": "Request body too large."}, status_code=413)
        if response is None and is_tool_call(body):
            message = await anyio.to_thread.run_sync(   # psycopg is synchronous
                lambda: ratelimit.check_and_count(ratelimit.client_ip(request), scope="mcp",
                                                  per_10min=config.MCP_RATE_LIMIT_PER_10MIN,
                                                  per_day=config.MCP_RATE_LIMIT_PER_DAY))
            if message:
                response = JSONResponse({"error": message}, status_code=429)
        if response is None and _sdk_app is None:
            log.error("MCP request before the session manager started (lifespan did not run)")
            response = JSONResponse({"error": "The MCP endpoint is not running."}, status_code=503)
        if response is not None:
            await response(scope, receive, send)
            return
        await _sdk_app(scope, replay(body, receive), send)

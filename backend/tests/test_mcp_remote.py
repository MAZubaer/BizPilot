"""Tests for the remote MCP endpoint /api/mcp (mcp_server/remote.py, PLAN.md 15).

Everything runs in-process over HTTP: FastAPI's TestClient (with the lifespan, which starts the
MCP session manager) for raw JSON-RPC, and the MCP SDK's own Streamable HTTP client over an ASGI
transport for a full handshake. The rate limiter is faked (no Neon), doc_search uses a fake search
(no Neon or Gemini) and no LLM is involved anywhere.
"""

import hashlib

import anyio
import httpx2
import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app import config, main, ratelimit
from mcp_server import remote, server

TOKEN = "t0ken-" + "x" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}
ACCEPT = {"Accept": "application/json, text/event-stream"}
TOOLS = {"list_tables", "describe_table", "sql_query", "analyse", "calculator", "doc_search"}


class Limiter:
    """Fake ratelimit.check_and_count: records each call, returns `message` (None = allowed)."""
    def __init__(self):
        self.calls, self.message = [], None

    def __call__(self, ip, scope="chat", per_10min=None, per_day=None):
        self.calls.append({"ip": ip, "scope": scope, "per_10min": per_10min, "per_day": per_day})
        return self.message


@pytest.fixture
def limiter(monkeypatch):
    fake = Limiter()
    monkeypatch.setattr(ratelimit, "check_and_count", fake)
    return fake


@pytest.fixture
def client(monkeypatch, limiter):
    monkeypatch.setenv("MCP_TOKEN", TOKEN)
    with TestClient(main.app) as c:   # `with` runs the lifespan: the session manager starts
        yield c


def rpc(client, method, params=None, headers=None, request_id=1):
    body = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        body["params"] = params
    return client.post(config.MCP_PATH, json=body, headers={**ACCEPT, **(AUTH if headers is None else headers)})


def call_tool(client, name, arguments):
    response = rpc(client, "tools/call", {"name": name, "arguments": arguments})
    assert response.status_code == 200, response.text
    return response.json()["result"]


def db_hash() -> str:
    return hashlib.sha256(config.DB_PATH.read_bytes()).hexdigest()


# ----------------------------------------------------------------------------- the protocol

def test_tools_list_over_http_is_stateless_json_with_the_read_only_tools(client, limiter):
    response = rpc(client, "tools/list")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")   # json_response=True
    assert "mcp-session-id" not in response.headers                           # stateless
    tools = response.json()["result"]["tools"]
    assert {t["name"] for t in tools} == TOOLS
    assert all(t["annotations"]["readOnlyHint"] is True for t in tools)
    assert limiter.calls == []                     # listing tools is not rate-limited


def test_tools_call_returns_the_same_model_sized_view_as_stdio(client):
    result = call_tool(client, "sql_query", {"query": "SELECT r.name, SUM(s.revenue_bdt) AS revenue "
                                             "FROM sales s JOIN regions r ON r.id = s.region_id GROUP BY r.name"})
    assert not result["isError"]
    view = result["structuredContent"]
    assert len(view["rows"]) == 4 and "Dhaka" in str(view["rows"])

    # An aggregate with 207 rows: the client sees the same 30 rows + summary the app's LLM would.
    big = call_tool(client, "sql_query", {"query": "SELECT month, product_id, SUM(revenue_bdt) AS revenue "
                                          "FROM sales GROUP BY month, product_id"})["structuredContent"]
    assert big["total_rows"] > config.LLM_MAX_ROWS and len(big["rows"]) == config.LLM_MAX_ROWS
    assert "revenue" in big["summary"]


@pytest.mark.parametrize("query, message", [
    ("DROP TABLE sales", "Only SELECT is allowed"),
    ("DELETE FROM sales", "Only SELECT is allowed"),
    ("UPDATE purchase_orders SET approved_by_role = 'Director'", "Only SELECT is allowed"),
    ("SELECT 1; DROP TABLE sales", "one"),
    ("SELECT * FROM sales", "rows"),             # long listing rejected, rows never returned
])
def test_sql_guards_still_reject_writes_over_http(client, query, message):
    before = db_hash()
    result = call_tool(client, "sql_query", {"query": query})
    assert result["isError"] and message.lower() in result["content"][0]["text"].lower()
    assert db_hash() == before


def test_analyse_source_sql_goes_through_the_same_guard(client):
    result = call_tool(client, "analyse", {"source_sql": "DELETE FROM sales", "operation": "sum",
                                           "metric": "revenue_bdt"})
    assert result["isError"] and "only select" in result["content"][0]["text"].lower()


def test_doc_search_works_and_is_rate_limited(client, limiter, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://fake")
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    hit = {"doc_name": "Procurement Policy", "section": "3.1", "title": "Approval levels"}
    monkeypatch.setattr(server, "search_policies",
                        lambda q: {"query": q, "hits": [hit], "quoted": "<<excerpt>> Director <<end>>"})
    result = call_tool(client, "doc_search", {"query": "approval limits"})
    assert not result["isError"]
    assert result["structuredContent"]["sections"] == [hit]
    assert len(limiter.calls) == 1


def test_the_real_mcp_client_connects_over_streamable_http(monkeypatch, limiter):
    """The SDK's own client: initialize handshake, list tools, call one, all over HTTP in-process."""
    monkeypatch.setenv("MCP_TOKEN", TOKEN)

    async def go():
        async with remote.running():   # what the lifespan does in production
            transport = httpx2.ASGITransport(app=main.app)
            async with httpx2.AsyncClient(transport=transport, base_url="https://bizpilot.test",
                                          headers=AUTH) as http:
                async with Client(streamable_http_client(f"https://bizpilot.test{config.MCP_PATH}",
                                                         http_client=http)) as mcp_client:
                    tools = (await mcp_client.list_tools()).tools
                    out = await mcp_client.call_tool("calculator", {"expression": "5,00,000 * 2"})
                    return {t.name for t in tools}, out

    names, out = anyio.run(go)
    assert names == TOOLS
    assert not out.is_error and "1000000" in str(out.structured_content).replace(",", "")
    assert limiter.calls and limiter.calls[-1]["scope"] == "mcp"


# ----------------------------------------------------------------------------- auth

@pytest.mark.parametrize("headers", [
    {},                                                   # no Authorization header
    {"Authorization": "Bearer wrong-token"},
    {"Authorization": f"Bearer {TOKEN}x"},                # one character more
    {"Authorization": f"Basic {TOKEN}"},                  # right secret, wrong scheme
    {"Authorization": TOKEN},                             # no scheme
])
def test_missing_or_wrong_token_gets_401(client, limiter, headers):
    response = rpc(client, "tools/call", {"name": "list_tables", "arguments": {}}, headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"].startswith("Bearer")
    assert response.json() == {"error": "Missing or invalid bearer token."}
    assert TOKEN not in response.text
    assert limiter.calls == []                            # rejected before the rate limiter or any tool


def test_scheme_is_case_insensitive(client):
    assert rpc(client, "tools/list", headers={"Authorization": f"bearer {TOKEN}"}).status_code == 200


@pytest.mark.parametrize("token", [None, "", "too-short"])
def test_endpoint_is_off_without_a_long_enough_mcp_token(client, monkeypatch, token):
    if token is None:
        monkeypatch.delenv("MCP_TOKEN")
    else:
        monkeypatch.setenv("MCP_TOKEN", token)
    response = rpc(client, "tools/list", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 503 and response.json() == {"error": "The MCP endpoint is not configured."}


def test_the_token_is_compared_in_constant_time(monkeypatch):
    seen = []
    real = remote.hmac.compare_digest
    monkeypatch.setattr(remote.hmac, "compare_digest", lambda a, b: seen.append((a, b)) or real(a, b))
    monkeypatch.setenv("MCP_TOKEN", TOKEN)
    request = remote.Request({"type": "http", "headers": [(b"authorization", b"Bearer nope")]})
    assert remote.auth_error(request).status_code == 401
    assert seen and len(seen[0][0]) == len(seen[0][1]) == 32   # sha256 digests: no length leak


def test_the_token_is_never_logged(client, caplog):
    with caplog.at_level("DEBUG"):
        rpc(client, "tools/call", {"name": "list_tables", "arguments": {}})
        rpc(client, "tools/list", headers={"Authorization": f"Bearer {TOKEN[:-1]}"})
    assert TOKEN not in caplog.text and TOKEN[:-1] not in caplog.text


# ----------------------------------------------------------------------------- limits

def test_rate_limit_returns_429_for_tool_calls(client, limiter):
    limiter.message = "You have sent 30 requests in the last 10 minutes. Please wait a few minutes and try again."
    response = rpc(client, "tools/call", {"name": "list_tables", "arguments": {}},
                   headers={**AUTH, "X-Forwarded-For": "203.0.113.9, 10.0.0.1"})
    assert response.status_code == 429 and response.json() == {"error": limiter.message}
    assert limiter.calls == [{"ip": "203.0.113.9", "scope": "mcp",
                              "per_10min": config.MCP_RATE_LIMIT_PER_10MIN,
                              "per_day": config.MCP_RATE_LIMIT_PER_DAY}]
    assert rpc(client, "tools/list").status_code == 200   # listing still works while limited


def test_mcp_calls_have_their_own_bucket_apart_from_chat():
    assert ratelimit.ip_hash("203.0.113.9") == hashlib.sha256(b"203.0.113.9").hexdigest()   # chat: unchanged
    assert ratelimit.ip_hash("203.0.113.9", "mcp") == hashlib.sha256(b"mcp:203.0.113.9").hexdigest()


def test_rate_limiter_uses_the_limits_it_is_given(monkeypatch):
    executed = []

    class Conn:
        def __enter__(self): return self
        def __exit__(self, *exc): return False
        def execute(self, sql, params):
            executed.append(params)
            return self
        def fetchone(self): return {"last_10min": 30, "last_day": 30}

    monkeypatch.setattr(ratelimit, "connect_neon", Conn)
    assert "30 requests" in ratelimit.check_and_count("1.2.3.4", scope="mcp", per_10min=30, per_day=300)
    assert executed == [(ratelimit.ip_hash("1.2.3.4", "mcp"),)]          # counted in the mcp bucket only
    assert ratelimit.check_and_count("1.2.3.4") is not None                 # chat default: 20 < 30, limited


def test_oversized_body_gets_413_and_get_gets_405(client):
    huge = "SELECT 1 -- " + "x" * config.MCP_MAX_BODY_BYTES
    assert rpc(client, "tools/call", {"name": "sql_query", "arguments": {"query": huge}}).status_code == 413
    assert client.get(config.MCP_PATH, headers={**ACCEPT, **AUTH}).status_code == 405


def test_stdio_server_is_untouched_by_the_http_endpoint():
    """The local server still runs over stdio with the same object (no HTTP settings leak into it)."""
    assert remote.mcp is server.mcp
    assert server.main.__module__ == "mcp_server.server"

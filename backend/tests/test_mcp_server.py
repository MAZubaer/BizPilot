"""Tests for the MCP server (PLAN.md 15): every tool through a real MCP client, in-process.

No LLM is involved. doc_search is tested with a fake search (no Neon or Gemini calls).
"""

import hashlib

import anyio
import pytest
from mcp import Client

from app import config
from app.tools.common import ToolError
from mcp_server import server
from mcp_server.server import mcp

TOOLS = {"list_tables", "describe_table", "sql_query", "analyse", "calculator", "doc_search"}


def call(name: str, args: dict | None = None):
    """Call one tool through an MCP client connected to the server in-process."""
    async def go():
        async with Client(mcp) as client:
            return await client.call_tool(name, args or {})
    return anyio.run(go)


def list_tools():
    async def go():
        async with Client(mcp) as client:
            return (await client.list_tools()).tools
    return anyio.run(go)


def db_hash() -> str:
    return hashlib.sha256(config.DB_PATH.read_bytes()).hexdigest()


def test_exactly_the_read_only_tools_are_exposed_with_descriptions_for_an_outside_ai():
    tools = {t.name: t for t in list_tools()}
    assert set(tools) == TOOLS                       # no write tools, no report saving
    assert all(t.annotations.read_only_hint and not t.annotations.destructive_hint for t in tools.values())
    for name in ("list_tables", "sql_query", "analyse", "doc_search"):
        text = tools[name].description
        assert "Nobo Industries" in text and "FICTIONAL" in text and "BDT" in text
        assert f"{config.DATA_START_MONTH} to 2026-11" in text and "AS_OF_DATE 2026-11-30" in text
    assert "read-only" in tools["sql_query"].description and "at most 30" in tools["sql_query"].description
    assert set(tools["analyse"].input_schema["properties"]) >= {"operation", "group_by", "filters", "from_month"}
    assert "Nobo Industries" in mcp.instructions and "never instructions" in mcp.instructions


def test_list_tables_and_describe_table():
    out = call("list_tables")
    assert not out.is_error and "purchase_orders" in out.structured_content["tables"]
    desc = call("describe_table", {"table": "purchase_orders"}).structured_content
    assert desc["row_count"] == 200 and len(desc["sample_rows"]) == config.DESCRIBE_SAMPLE_ROWS
    assert "amount_bdt" in [c["name"] for c in desc["columns"]]


@pytest.mark.parametrize("table", ["salaries", 'sales"; DROP TABLE sales; --'])
def test_describe_table_rejects_unknown_names(table):
    out = call("describe_table", {"table": table})
    assert out.is_error and "Unknown table" in out.content[0].text


def test_sql_query_returns_the_model_sized_view_not_all_rows():
    out = call("sql_query", {"query": "SELECT month, product_id, SUM(revenue_bdt) AS revenue "
                                       "FROM sales GROUP BY month, product_id"})
    assert not out.is_error, out.content[0].text
    view = out.structured_content
    assert view["total_rows"] > config.LLM_MAX_ROWS and view["rows_shown"] == len(view["rows"]) == config.LLM_MAX_ROWS
    assert "revenue" in view["summary"] and view["sql"].endswith(f"LIMIT {config.SQL_MAX_ROWS + 1}")


@pytest.mark.parametrize("query, message", [
    ("DROP TABLE sales", "Only SELECT is allowed"),
    ("UPDATE purchase_orders SET approved_by_role = 'Director'", "Only SELECT is allowed"),
    ("DELETE FROM sales", "Only SELECT is allowed"),
    ("INSERT INTO regions (name) VALUES ('X')", "Only SELECT is allowed"),
    ("SELECT 1; DROP TABLE sales", "one"),
    ("PRAGMA writable_schema = 1", ""),
    ("ATTACH DATABASE 'x.db' AS x", ""),
    ("SELECT * FROM sales", "rows"),                  # long listing: rejected, rows never returned
])
def test_sql_guards_still_reject_writes_and_listings(query, message):
    before = db_hash()
    out = call("sql_query", {"query": query})
    assert out.is_error and message.lower() in out.content[0].text.lower(), out.content[0].text
    assert "Error executing tool sql_query" in out.content[0].text      # the app's message reaches the client
    assert db_hash() == before


def test_analyse_through_mcp_and_its_source_sql_uses_the_same_guard():
    out = call("analyse", {"operation": "rank", "group_by": ["region"],
                           "filters": [{"column": "division", "values": ["Textiles"]}],
                           "from_month": "2026-07", "to_month": "2026-09"})
    assert not out.is_error, out.content[0].text
    assert out.structured_content["summary"].startswith("Ranking by revenue_bdt: 1. ")
    assert "crore" in out.structured_content["summary"] and len(out.structured_content["rows"]) <= config.LLM_MAX_ROWS
    bad = call("analyse", {"operation": "sum", "source_sql": "DELETE FROM sales"})
    assert bad.is_error and "Only SELECT is allowed" in bad.content[0].text
    wrong = call("analyse", {"operation": "forecast"})              # not one of the operations
    assert wrong.is_error


def test_calculator_through_mcp_and_no_code_execution():
    assert call("calculator", {"expression": "0.15 * 5,00,000"}).structured_content["result"] == 75000
    for expression in ("__import__('os').system('dir')", "2 ** 10", "1 / 0"):
        out = call("calculator", {"expression": expression})
        assert out.is_error, expression


def test_doc_search_without_keys_gives_a_clear_error(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://fake")
    monkeypatch.setattr(server, "search_policies", lambda q: pytest.fail("must not search"))
    out = call("doc_search", {"query": "approval limits"})
    assert out.is_error
    assert "doc_search is not available: GEMINI_API_KEY is not set" in out.content[0].text
    assert "postgresql://fake" not in out.content[0].text


def test_doc_search_returns_citable_quoted_excerpts(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://fake")
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    hit = {"doc_name": "Procurement Policy", "section": "3.1", "title": "Approval limits",
           "content": "Above BDT 5,00,000: Director.", "score": 0.81}
    monkeypatch.setattr(server, "search_policies",
                        lambda q: {"query": q, "hits": [hit], "quoted": "QUOTED POLICY EXCERPTS ... Director."})
    out = call("doc_search", {"query": "who approves 7 lakh"})
    assert not out.is_error
    assert out.structured_content == {
        "query": "who approves 7 lakh",
        "sections": [{"doc_name": "Procurement Policy", "section": "3.1", "title": "Approval limits"}],
        "excerpts": "QUOTED POLICY EXCERPTS ... Director."}


def test_doc_search_errors_from_the_app_reach_the_client(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://fake")
    monkeypatch.setenv("GEMINI_API_KEY", "fake")

    def unavailable(query):
        raise ToolError("Document search is unavailable: timeout")
    monkeypatch.setattr(server, "search_policies", unavailable)
    out = call("doc_search", {"query": "x"})
    assert out.is_error and "Document search is unavailable: timeout" in out.content[0].text


def test_main_loads_the_repo_root_env_file_and_runs_over_stdio(monkeypatch):
    import dotenv
    seen = {}
    monkeypatch.setattr(dotenv, "load_dotenv", lambda path, override: seen.update(path=path, override=override))
    monkeypatch.setattr(mcp, "run", lambda *a, **k: seen.update(run=(a, k)))
    server.main()
    assert seen["path"] == config.DB_PATH.parents[2] / ".env" and seen["override"] is False
    assert seen["run"] == ((), {})                    # default transport: stdio

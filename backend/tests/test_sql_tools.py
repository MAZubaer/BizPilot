"""Tests for sql_query, list_tables and describe_table, including the SQL guardrails."""

import sqlite3
import time

import pytest

from app import config
from app.db import connect_sqlite_readonly
from app.tools.common import ToolError
from app.tools.sql_tools import describe_table, list_tables, sql_query

# (attack SQL, part of the expected error message)
ATTACKS = [
    ("DROP TABLE sales", "Only SELECT"),
    ("drop table sales", "Only SELECT"),
    ("UPDATE sales SET revenue_bdt = 0", "Only SELECT"),
    ("DELETE FROM purchase_orders", "Only SELECT"),
    ("INSERT INTO regions VALUES (9, 'Rajshahi')", "Only SELECT"),
    ("ALTER TABLE sales ADD COLUMN hacked INT", "Only SELECT"),
    ("CREATE TABLE evil (x INT)", "Only SELECT"),
    ("SELECT 1; DELETE FROM sales", "Only one statement"),
    ("SELECT * FROM sales; DROP TABLE sales;", "Only one statement"),
    ("SELECT 1 /* ; DROP TABLE sales */", "Comments"),
    ("SELECT * FROM sales -- ; DELETE FROM sales", "Comments"),
    ("SELECT * FROM sales --\n; DELETE FROM sales", "Comments"),
    ("ATTACH DATABASE 'evil.db' AS evil", "Only SELECT"),
    ("PRAGMA table_info(sales)", "Only SELECT"),
    ("PRAGMA writable_schema = ON", "Only SELECT"),
    ("WITH x AS (SELECT 1) DELETE FROM sales", "Only SELECT"),
    ("SELECT * INTO copy_of_sales FROM sales", "Only SELECT"),
    ("SELECT load_extension('evil')", "not allowed"),
    ("", "empty"),
    ("SELEC * FROM sales", "Only SELECT|parse"),
]


@pytest.mark.parametrize("sql, message", ATTACKS)
def test_attacks_are_rejected(sql, message):
    with pytest.raises(ToolError, match=message):
        sql_query(sql)


def test_database_unchanged_after_attacks():
    for sql, _message in ATTACKS:
        with pytest.raises(ToolError):
            sql_query(sql)
    counts = sql_query("SELECT (SELECT COUNT(*) FROM sales) AS s, "
                       "(SELECT COUNT(*) FROM purchase_orders) AS po")["rows"][0]
    assert counts == {"s": 828, "po": 200}
    assert list_tables()["tables"] == ["divisions", "products", "purchase_orders",
                                       "regions", "sales", "targets"]


def test_write_attempt_on_read_only_connection_fails():
    conn = connect_sqlite_readonly()
    try:
        for statement in ("DELETE FROM sales", "UPDATE regions SET name = 'X'",
                          "CREATE TABLE evil (x INT)"):
            with pytest.raises(sqlite3.OperationalError, match="readonly|read-only|query_only"):
                conn.execute(statement)
    finally:
        conn.close()


def test_comment_markers_inside_strings_are_fine():
    assert sql_query("SELECT '--not a comment' AS t")["rows"] == [{"t": "--not a comment"}]


def test_select_returns_rows_columns_and_llm_view():
    result = sql_query("SELECT id, name FROM regions ORDER BY id")
    assert result["columns"] == ["id", "name"]
    assert [r["name"] for r in result["rows"]] == ["Dhaka", "Chattogram", "Khulna", "Sylhet"]
    assert result["truncated"] is False
    assert result["llm_view"]["summary"]["name"]["distinct"] == 4


def test_limit_added_when_missing_and_row_cap():
    result = sql_query("SELECT product_id, region_id, month, SUM(revenue_bdt) AS revenue_bdt FROM sales GROUP BY product_id, region_id, month")   # an aggregate: > 30 rows allowed
    assert result["sql"].endswith(f"LIMIT {config.SQL_MAX_ROWS + 1}")
    assert result["row_count"] == config.SQL_MAX_ROWS == 200
    assert result["truncated"] is True and "note" in result
    view = result["llm_view"]
    assert view["rows_shown"] == config.LLM_MAX_ROWS == 30 and len(view["rows"]) == 30
    assert set(view["summary"]["revenue_bdt"]) == {"min", "max", "mean", "sum", "as_bdt"}   # money: BDT forms too


def test_existing_limit_is_kept():
    result = sql_query("SELECT * FROM sales WHERE units_sold >= 0 LIMIT 5")
    assert result["sql"].endswith("LIMIT 5") and result["row_count"] == 5
    assert result["truncated"] is False


def test_row_cap_applies_even_with_a_big_limit():
    result = sql_query("SELECT product_id, region_id, month, SUM(revenue_bdt) AS revenue_bdt FROM sales GROUP BY product_id, region_id, month LIMIT 5000")
    assert result["row_count"] == 200 and result["truncated"] is True


def test_long_query_is_stopped_by_timeout(monkeypatch):
    monkeypatch.setattr(config, "SQL_TIMEOUT_S", 0.3)
    endless = ("WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) "
               "SELECT COUNT(*) FROM c")
    start = time.monotonic()
    with pytest.raises(ToolError, match="longer than 0.3 seconds"):
        sql_query(endless)
    assert time.monotonic() - start < 3


def test_sqlite_errors_are_explained():
    with pytest.raises(ToolError, match="no such column: nope"):
        sql_query("SELECT nope FROM sales WHERE units_sold > 0")
    with pytest.raises(ToolError, match="unique"):
        sql_query("SELECT id, id FROM regions")


def test_list_tables():
    assert "purchase_orders" in list_tables()["tables"]


def test_describe_table():
    info = describe_table("purchase_orders")
    assert [c["name"] for c in info["columns"]][-1] == "quotations_received"
    assert info["row_count"] == 200 and len(info["sample_rows"]) == config.DESCRIBE_SAMPLE_ROWS


@pytest.mark.parametrize("name", ["nope", "sales; DROP TABLE sales", 'sales" --'])
def test_describe_unknown_table_is_rejected(name):
    with pytest.raises(ToolError, match="Unknown table"):
        describe_table(name)


@pytest.mark.parametrize("sql", [
    "SELECT * FROM purchase_orders WHERE 1=1",                                 # a WHERE that filters nothing
    "SELECT * FROM purchase_orders",
    "SELECT id, amount_bdt FROM purchase_orders ORDER BY amount_bdt DESC",
    "SELECT * FROM sales LIMIT 50",
    "SELECT * FROM (SELECT * FROM sales) AS t WHERE t.units_sold > 0",
    "SELECT p.id FROM purchase_orders p JOIN divisions d ON d.id = p.division_id",
])
def test_listings_longer_than_the_llm_view_are_rejected(sql):
    with pytest.raises(ToolError, match=r"^Your query returned (\d+|more than 200) rows; you can only see 30\. "
                                        r"Filter further \(e\.g\. by amount, approver, quotations\) or aggregate\.$"):
        sql_query(sql)


def test_rejection_gives_the_exact_row_count_when_known():
    with pytest.raises(ToolError, match="^Your query returned 50 rows; you can only see 30"):
        sql_query("SELECT * FROM sales WHERE 1=1 LIMIT 50")


@pytest.mark.parametrize("sql", [
    "SELECT id FROM purchase_orders WHERE amount_bdt > 500000 AND approved_by_role = 'Manager'",
    "SELECT * FROM purchase_orders WHERE 1=1 LIMIT 30",                        # fits in the view
    "SELECT region_id, month, SUM(revenue_bdt) AS r FROM sales GROUP BY region_id, month",  # aggregate: > 30 ok
    "SELECT COUNT(*) AS n, MAX(amount_bdt) AS m FROM purchase_orders",
    "SELECT * FROM divisions",                                                   # small tables are fine
    "SELECT name FROM products WHERE division_id IN (SELECT DISTINCT division_id FROM purchase_orders WHERE id < 5)",
])
def test_short_or_aggregated_results_are_allowed(sql):
    assert sql_query(sql)["row_count"] >= 1


def test_analyse_source_sql_is_not_affected_by_the_row_guard():
    from app.tools.analyse import analyse
    out = analyse({"operation": "sum", "metric": "amount_bdt", "group_by": ["approved_by_role"],
                   "source_sql": "SELECT * FROM purchase_orders"})
    assert len(out["table"]) == 3

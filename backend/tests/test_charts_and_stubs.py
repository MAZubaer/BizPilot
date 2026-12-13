"""Tests for chart_spec and save_report_draft input checks. Neon round trip: test_neon_integration.py."""

import pytest

from app.tools.analyse import analyse
from app.tools.charts import chart_spec
from app.tools.common import ToolError
from app.tools.reports import save_report_draft

ROWS = [{"region": "Dhaka", "revenue_bdt": 10.0, "units": 3},
        {"region": "Khulna", "revenue_bdt": 4.5, "units": 1}]


def test_bar_and_line_specs():
    spec = chart_spec(ROWS, "bar", "region", ["revenue_bdt", "units"], title="By region")
    assert spec["type"] == "bar" and spec["xKey"] == "region" and spec["title"] == "By region"
    assert [s["dataKey"] for s in spec["series"]] == ["revenue_bdt", "units"]
    assert spec["data"][0] == {"region": "Dhaka", "revenue_bdt": 10.0, "units": 3}
    assert chart_spec(ROWS, "line", "region", "revenue_bdt")["series"][0]["name"] == "revenue bdt"


def test_pie_spec():
    spec = chart_spec(ROWS, "pie", "region", "revenue_bdt")
    assert spec == {"type": "pie", "title": "", "nameKey": "region", "dataKey": "revenue_bdt",
                    "data": [{"region": "Dhaka", "revenue_bdt": 10.0},
                             {"region": "Khulna", "revenue_bdt": 4.5}]}


def test_chart_from_analyse_trend_table():
    trend = analyse({"operation": "trend", "group_by": ["division"],
                     "from_month": "2026-01", "to_month": "2026-11"})
    spec = chart_spec(trend["table"], "line", "month", trend["columns"][1:])
    assert len(spec["data"]) == 11 and len(spec["series"]) == 3


@pytest.mark.parametrize("args, message", [
    ((ROWS, "scatter", "region", "revenue_bdt"), "chart_type must be"),
    (([], "bar", "region", "revenue_bdt"), "non-empty list"),
    ((ROWS, "bar", "city", "revenue_bdt"), "Column 'city' is not in the data"),
    ((ROWS, "bar", "region", ["profit"]), "Column 'profit' is not in the data"),
    ((ROWS, "bar", "revenue_bdt", "region"), "must be numeric"),
    ((ROWS, "pie", "region", ["revenue_bdt", "units"]), "exactly one value column"),
    (([{"x": "a", "y": -1}], "pie", "x", "y"), "negative"),
    ((ROWS, "bar", "region", []), "at least one"),
])
def test_chart_errors(args, message):
    with pytest.raises(ToolError, match=message):
        chart_spec(*args)


@pytest.mark.parametrize("title, markdown, message", [
    ("  ", "# Report", "needs a title"),
    ("Q3 review", "", "needs a title"),
    ("x" * 201, "# Report", "too long"),
])
def test_report_draft_input_checks(title, markdown, message):
    with pytest.raises(ToolError, match=message):
        save_report_draft("session-1", title, markdown)


def test_report_storage_unavailable_is_a_tool_error(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ToolError, match="Report storage is unavailable: DATABASE_URL is not set"):
        save_report_draft("session-1", "Q3 review", "# Report")

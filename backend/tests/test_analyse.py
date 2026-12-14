"""Tests for the analyse tool, checked against data/ground_truth.json and plain SQL."""

import json

import pytest

from app import config
from app.tools.analyse import analyse
from app.tools.common import ToolError
from app.tools.sql_tools import sql_query


@pytest.fixture(scope="module")
def truth():
    return json.loads(config.GROUND_TRUTH_PATH.read_text(encoding="utf-8"))


def test_compare_to_target_finds_khulna_building_materials_q3(truth):
    result = analyse({"operation": "compare_to_target", "group_by": ["division", "region"],
                      "from_month": "2026-07", "to_month": "2026-09"})
    missed = [r for r in result["table"] if not r["met_target"]]
    assert [(r["division"], r["region"]) for r in missed] == [("Building Materials", "Khulna")]
    assert missed[0]["shortfall_pct"] == 17.99
    expected = truth["P1_target_miss_last_quarter"]["missed_targets"][0]
    assert missed[0]["shortfall_pct"] == expected["shortfall_pct"]
    assert missed[0]["target_bdt"] == expected["target_bdt"]
    assert all(100 <= r["attainment_pct"] <= 108 for r in result["table"] if r["met_target"])
    assert len(result["table"]) == 12 and "Khulna" in result["summary"]


def test_compare_to_target_joins_on_month_division_and_region():
    """Each target must be matched once per month, not once per product (3 products/division)."""
    result = analyse({"operation": "compare_to_target",
                      "filters": {"division": "Building Materials", "region": "Khulna"},
                      "from_month": "2026-07", "to_month": "2026-09"})
    [by_sql] = sql_query("""
        SELECT SUM(t.target_revenue_bdt) AS target,
               SUM((SELECT SUM(s.revenue_bdt) FROM sales s JOIN products p ON p.id = s.product_id
                    WHERE s.month = t.month AND s.region_id = t.region_id
                      AND p.division_id = t.division_id)) AS actual
        FROM targets t WHERE t.division_id = 1 AND t.region_id = 3
          AND t.month BETWEEN '2026-07' AND '2026-09'""")["rows"]
    [row] = result["table"]
    assert (row["target_bdt"], row["revenue_bdt"]) == (by_sql["target"], by_sql["actual"])


@pytest.mark.parametrize("group_by", [["region"], ["month"], ["product"], ["division"], []])
def test_compare_to_target_always_uses_division_and_region(group_by):
    result = analyse({"operation": "compare_to_target", "group_by": group_by,
                      "from_month": "2026-07", "to_month": "2026-09"})
    assert result["row_count"] == 12 and result["columns"][:2] == ["division", "region"]
    summary = result["summary"]
    # The one pair below 100% comes first, in the table and in the summary.
    assert (result["table"][0]["division"], result["table"][0]["region"]) == ("Building Materials", "Khulna")
    assert ("1 of 12 pairs below target: Building Materials / Khulna at 82.01% of target (revenue "
            "18.42 crore (184,189,167 BDT), target 22.46 crore (224,600,000 BDT); 17.99% short, "
            "4.04 crore (40,410,833 BDT) below target)") in summary   # ready-made BDT forms, crore first
    assert ("replaced by division and region" in summary) == bool(group_by)
    # Region totals only when grouped by region.
    assert ("Region totals: Khulna at 94.20% of target" in summary) == (group_by == ["region"])


@pytest.mark.parametrize("operation", ["trend", "growth_pct"])
def test_trend_and_growth_default_to_full_data_period(truth, operation):
    result = analyse({"operation": operation, "filters": {"division": "Consumer Goods"}})
    assert (result["request"]["from_month"], result["request"]["to_month"]) == ("2025-01", "2026-11")
    assert result["note"].startswith("No from_month or to_month given: used 2025-01 to 2026-11")
    if operation == "trend":
        assert "avg +1.49%/month" in result["summary"]
    half = analyse({"operation": operation, "from_month": "2026-06"})
    assert half["note"].startswith("No to_month given: used 2026-06 to 2026-11")
    assert "note" not in analyse({"operation": operation, "from_month": "2026-06", "to_month": "2026-11"})


def test_growth_pct_finds_tiles_falling(truth):
    result = analyse({"operation": "growth_pct", "group_by": ["product"],
                      "from_month": "2026-06", "to_month": "2026-11"})
    first = result["table"][0]
    assert first["product"] == "Tiles" and first["growth_pct"] == -12.17
    expected = truth["P4_falling_products_last_6_months"]["change_pct_by_product"]
    assert {r["product"]: r["growth_pct"] for r in result["table"]} == expected


def test_rank_finds_chattogram_top_for_textiles(truth):
    result = analyse({"operation": "rank", "group_by": ["region"],
                      "filters": {"division": "Textiles"}})
    top = result["table"][0]
    assert top["rank"] == 1 and top["region"] == "Chattogram"
    expected = truth["P6_textiles_top_region"]["revenue_by_region_bdt"]
    assert {r["region"]: round(r["revenue_bdt"]) for r in result["table"]} == expected


def test_trend_gives_monthly_textiles_series(truth):
    result = analyse({"operation": "trend", "filters": {"division": "Textiles"},
                      "from_month": "2026-01", "to_month": "2026-11"})
    assert result["columns"] == ["month", "revenue_bdt"] and result["row_count"] == 11
    expected = truth["P2_textiles_eid_peaks"]["monthly_revenue_bdt"]
    assert {r["month"]: round(r["revenue_bdt"]) for r in result["table"]} == \
        {m: v for m, v in expected.items() if m.startswith("2026")}


def test_trend_by_group_is_wide_for_line_charts():
    result = analyse({"operation": "trend", "group_by": ["division"],
                      "from_month": "2026-06", "to_month": "2026-11"})
    assert result["columns"] == ["month", "Building Materials", "Consumer Goods", "Textiles"]
    assert "Consumer Goods" in result["summary"]


def test_sum_and_mean_match_sql():
    by_sql = sql_query("""SELECT d.name AS division, SUM(s.revenue_bdt) AS total,
                                 AVG(s.revenue_bdt) AS avg
                          FROM sales s JOIN products p ON p.id = s.product_id
                          JOIN divisions d ON d.id = p.division_id
                          WHERE s.month BETWEEN '2025-01' AND '2025-12' GROUP BY d.name""")["rows"]
    total = analyse({"operation": "sum", "group_by": ["division"],
                     "from_month": "2025-01", "to_month": "2025-12"})
    mean = analyse({"operation": "mean", "group_by": ["division"],
                    "from_month": "2025-01", "to_month": "2025-12"})
    totals = {r["division"]: r["revenue_bdt"] for r in total["table"]}
    means = {r["division"]: r["revenue_bdt"] for r in mean["table"]}
    for row in by_sql:
        assert totals[row["division"]] == pytest.approx(row["total"])
        assert means[row["division"]] == pytest.approx(row["avg"], abs=0.01)


def test_custom_source_sql_on_purchase_orders():
    result = analyse({"operation": "sum", "metric": "amount_bdt", "group_by": ["approved_by_role"],
                      "source_sql": "SELECT approved_by_role, amount_bdt FROM purchase_orders"})
    total = sql_query("SELECT SUM(amount_bdt) AS t FROM purchase_orders")["rows"][0]["t"]
    assert sum(r["amount_bdt"] for r in result["table"]) == pytest.approx(total)


def test_filters_are_case_insensitive():
    result = analyse({"operation": "sum", "filters": {"region": "khulna", "division": ["textiles"]}})
    assert result["row_count"] == 1 and result["table"][0]["revenue_bdt"] > 0


# ---------------------------------------------------------------- clear errors

@pytest.mark.parametrize("source_sql, message", [
    ("DELETE FROM sales", "Only SELECT"),
    ("SELECT 1; DROP TABLE sales", "Only one statement"),
    ("SELECT * FROM sales /* hidden */", "Comments"),
    ("PRAGMA table_info(sales)", "Only SELECT"),
])
def test_source_sql_goes_through_the_sql_guard(source_sql, message):
    with pytest.raises(ToolError, match=message):
        analyse({"operation": "sum", "source_sql": source_sql})


@pytest.mark.parametrize("request_, message", [
    ({"operation": "trend", "source_sql": "SELECT amount_bdt AS revenue_bdt FROM purchase_orders"},
     "Unknown column 'month'"),
    ({"operation": "sum", "filters": {"month": "2026-07"}}, "set from_month and to_month"),
    ({"operation": "growth_pct", "from_month": "June 2026", "to_month": "2026-11"}, "YYYY-MM"),
    ({"operation": "sum", "from_month": "2026-13"}, "YYYY-MM"),
    ({"operation": "sum", "from_month": "2027-01"}, "Data covers 2025-01 to 2026-11"),
    ({"operation": "sum", "from_month": "2026-11", "to_month": "2026-01"}, "is after"),
    ({"operation": "median"}, "Invalid analyse request"),
    ({"operation": "sum", "metric": "profit"}, "Unknown column 'profit'"),
    ({"operation": "sum", "metric": "product"}, "must be a numeric column"),
    ({"operation": "sum", "group_by": ["country"]}, "Unknown column 'country'"),
    ({"operation": "sum", "filters": {"region": "Rajshahi"}}, "Valid values"),
    ({"operation": "rank"}, "rank needs group_by"),
    ({"operation": "compare_to_target", "metric": "units_sold"}, "only works with metric 'revenue_bdt'"),
    ({"operation": "compare_to_target", "filters": {"product": "Tiles"}}, "remove the product filter"),
    ({"operation": "sum", "metric": "__import__('os').system('dir')"}, "Unknown column"),
])
def test_bad_requests_get_clear_errors(request_, message):
    with pytest.raises(ToolError, match=message):
        analyse(request_)


def test_trend_summary_has_total_peak_low_and_flags_seasonal_series(truth):
    textiles = analyse({"operation": "trend", "filters": {"division": "Textiles"},
                        "from_month": "2026-01", "to_month": "2026-11"})["summary"]
    monthly = {m: v for m, v in truth["P2_textiles_eid_peaks"]["monthly_revenue_bdt"].items()
               if m.startswith("2026")}
    peak, low = max(monthly, key=monthly.get), min(monthly, key=monthly.get)
    total = sum(monthly.values())
    assert f"total {total / 1e7:.2f} crore ({total:,} BDT)" in textiles     # 313.73 crore (3,137,323,328 BDT)
    assert f"peak {peak} (" in textiles and f"lowest {low} (" in textiles and "first-to-last +1.30%" in textiles
    assert "SEASONAL" in textiles and "report the first-to-last change" in textiles   # Eid peaks
    # Every month far above the median is listed, highest first: both Eid months, not just the top one.
    top2 = truth["P2_textiles_eid_peaks"]["top_2_months_by_year"]["2026"]
    top2 = sorted(top2, key=monthly.get, reverse=True)
    assert f"peak months (more than 25% above the median month): {top2[0]}, {top2[1]}." in textiles
    steady = analyse({"operation": "trend", "filters": {"division": "Consumer Goods"}})["summary"]
    assert "avg +1.49%/month" in steady and "SEASONAL" not in steady


# ----------------------------------------------------------------------------- ready-made BDT forms

@pytest.mark.parametrize("value, text", [
    # From 1 crore up: the crore form first, full digits only as a reference in brackets.
    (184_189_167, "18.42 crore (184,189,167 BDT)"), (2_576_326_639, "257.63 crore (2,576,326,639 BDT)"),
    (-40_410_833, "-4.04 crore (-40,410,833 BDT)"), (10_000_000, "1.00 crore (10,000,000 BDT)"),
    # Below 1 crore: Indian digit grouping, plus lakh from 1 lakh up.
    (685_000, "6,85,000 BDT = 6.85 lakh"), (9_999_999, "99,99,999 BDT = 100.00 lakh"),
    (45_000, "45,000 BDT"), (999, "999 BDT")])
def test_bdt_text_gives_crore_first_or_indian_digits_and_lakh(value, text):
    from app.tools.common import bdt_text
    assert bdt_text(value) == text


def test_money_summaries_have_bdt_forms_but_unit_summaries_do_not():
    money = analyse({"operation": "rank", "group_by": ["region"]})["summary"]
    assert "crore (" in money and " BDT)" in money
    units = analyse({"operation": "rank", "group_by": ["region"], "metric": "units_sold"})["summary"]
    assert "BDT" not in units and "crore" not in units


def test_sql_summary_gives_bdt_forms_for_money_columns():
    view = sql_query("SELECT region_id, SUM(revenue_bdt) AS revenue_bdt, SUM(units_sold) AS units "
                     "FROM sales GROUP BY region_id")["llm_view"]
    as_bdt = view["summary"]["revenue_bdt"]["as_bdt"]
    assert set(as_bdt) == {"min", "max", "sum"} and " crore (" in as_bdt["sum"]
    assert "as_bdt" not in view["summary"]["units"]


def test_rank_summary_lists_every_group_with_its_ready_made_amount(truth):
    summary = analyse({"operation": "rank", "group_by": ["region"], "filters": {"division": "Textiles"}})["summary"]
    assert summary == ("Ranking by revenue_bdt: 1. Chattogram (257.63 crore (2,576,326,639 BDT)); "
                       "2. Dhaka (204.21 crore (2,042,132,077 BDT)); 3. Khulna (102.72 crore (1,027,175,425 BDT)); "
                       "4. Sylhet (77.02 crore (770,216,218 BDT)).")
    units = analyse({"operation": "rank", "group_by": ["region"], "metric": "units_sold"})["summary"]
    assert units.startswith("Ranking by units_sold: 1. ") and units.count(";") == 3 and "crore" not in units


def test_rank_summary_stops_at_the_rows_the_model_sees():
    summary = analyse({"operation": "rank", "group_by": ["product", "region"]})["summary"]
    assert f"{config.LLM_MAX_ROWS}. " in summary and f"{config.LLM_MAX_ROWS + 1}. " not in summary
    assert summary.endswith("more.") and "; +" in summary

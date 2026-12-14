"""Checks the generated Nobo Industries data (M1).

The database is opened read-only. Each pattern is re-checked with its own SQL,
independent of the generator, and compared with data/ground_truth.json.
Run `python -m scripts.generate_data` from backend/ first.
"""

import json
import re
import sqlite3

import pytest

from app import config
from scripts.generate_data import compute_ground_truth, required_approver

LAST_QUARTER = ("2026-07", "2026-08", "2026-09")  # Q3 2026, given AS_OF_DATE 2026-11-30
LAST_6_MONTHS = ("2026-06", "2026-11")             # first and last month of the window


@pytest.fixture(scope="module")
def conn():
    if not config.DB_PATH.exists():
        pytest.fail("backend/data/nobo.db is missing: run `python -m scripts.generate_data`")
    connection = sqlite3.connect(f"{config.DB_PATH.as_uri()}?mode=ro", uri=True)
    yield connection
    connection.close()


@pytest.fixture(scope="module")
def truth():
    if not config.GROUND_TRUTH_PATH.exists():
        pytest.fail("ground_truth.json is missing: run `python -m scripts.generate_data`")
    return json.loads(config.GROUND_TRUTH_PATH.read_text(encoding="utf-8"))


def rows(conn, sql, params=()):
    return conn.execute(sql, params).fetchall()


# ---------------------------------------------------------------- structure

def test_database_is_opened_read_only(conn):
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM sales")


def test_schema_matches_plan(conn):
    expected = {
        "divisions": ["id", "name"],
        "products": ["id", "name", "division_id", "unit", "unit_price_bdt"],
        "regions": ["id", "name"],
        "sales": ["id", "month", "product_id", "region_id", "units_sold", "revenue_bdt"],
        "targets": ["id", "month", "division_id", "region_id", "target_revenue_bdt"],
        "purchase_orders": ["id", "order_date", "division_id", "vendor", "amount_bdt",
                            "approved_by_role", "quotations_received"],
    }
    for table, columns in expected.items():
        assert [r[1] for r in rows(conn, f"PRAGMA table_info({table})")] == columns


def test_row_counts(conn, truth):
    counts = {t: rows(conn, f"SELECT COUNT(*) FROM {t}")[0][0] for t in truth["row_counts"]}
    assert counts == {"divisions": 3, "products": 9, "regions": 4, "sales": 828,
                      "targets": 276, "purchase_orders": 200}
    assert counts == truth["row_counts"]


def test_months_cover_jan_2025_to_nov_2026(conn):
    months = [r[0] for r in rows(conn, "SELECT DISTINCT month FROM sales ORDER BY month")]
    assert len(months) == 23 and months[0] == "2025-01" and months[-1] == "2026-11"
    per_month = rows(conn, "SELECT COUNT(*) FROM sales GROUP BY month")
    assert {r[0] for r in per_month} == {36}  # 9 products x 4 regions every month
    assert rows(conn, "SELECT MIN(order_date), MAX(order_date) FROM purchase_orders")[0][0] >= "2025-01-01"
    assert rows(conn, "SELECT MAX(order_date) FROM purchase_orders")[0][0] <= "2026-11-30"


def test_ground_truth_is_up_to_date(conn, truth):
    """ground_truth.json must equal what the rules compute from the current database."""
    assert json.loads(json.dumps(compute_ground_truth(conn))) == truth


# ---------------------------------------------------------------- patterns

def test_p1_only_khulna_building_materials_missed_q3_target(conn, truth):
    marks = ",".join("?" * len(LAST_QUARTER))
    actual = dict(((d, r), v) for d, r, v in rows(conn, f"""
        SELECT d.name, r.name, SUM(s.revenue_bdt) FROM sales s
        JOIN products p ON p.id = s.product_id JOIN divisions d ON d.id = p.division_id
        JOIN regions r ON r.id = s.region_id
        WHERE s.month IN ({marks}) GROUP BY d.name, r.name""", LAST_QUARTER))
    target = dict(((d, r), v) for d, r, v in rows(conn, f"""
        SELECT d.name, r.name, SUM(t.target_revenue_bdt) FROM targets t
        JOIN divisions d ON d.id = t.division_id JOIN regions r ON r.id = t.region_id
        WHERE t.month IN ({marks}) GROUP BY d.name, r.name""", LAST_QUARTER))
    attainment = {pair: actual[pair] / target[pair] * 100 for pair in actual}

    missed = [pair for pair, att in attainment.items() if att < 100]
    assert missed == [("Building Materials", "Khulna")]
    assert 17 <= 100 - attainment[("Building Materials", "Khulna")] <= 19  # about 18% short
    for pair, att in attainment.items():
        if pair != ("Building Materials", "Khulna"):
            assert 100 <= att <= 108, pair

    truth_miss = truth["P1_target_miss_last_quarter"]["missed_targets"]
    assert [(m["division"], m["region"]) for m in truth_miss] == missed


def test_p2_textiles_peak_in_feb_and_mar(conn, truth):
    monthly = rows(conn, """
        SELECT s.month, SUM(s.revenue_bdt) FROM sales s
        JOIN products p ON p.id = s.product_id WHERE p.division_id = 2 GROUP BY s.month""")
    for year in ("2025", "2026"):
        in_year = sorted((v, m) for m, v in monthly if m.startswith(year))
        assert sorted(m for _v, m in in_year[-2:]) == [f"{year}-02", f"{year}-03"]
    assert truth["P2_textiles_eid_peaks"]["top_2_months_by_year"] == {
        "2025": ["2025-02", "2025-03"], "2026": ["2026-02", "2026-03"]}


def test_p3_consumer_goods_grow_about_1_5_pct_per_month(conn, truth):
    monthly = [v for _m, v in rows(conn, """
        SELECT s.month, SUM(s.revenue_bdt) FROM sales s
        JOIN products p ON p.id = s.product_id WHERE p.division_id = 3
        GROUP BY s.month ORDER BY s.month""")]
    cmgr = ((monthly[-1] / monthly[0]) ** (1 / (len(monthly) - 1)) - 1) * 100
    assert 1.2 <= cmgr <= 1.8
    assert 1.3 <= truth["P3_consumer_goods_growth"]["monthly_growth_pct_trend_fit"] <= 1.7


def test_p4_only_tiles_fall_about_12_pct_in_last_6_months(conn, truth):
    first, last = LAST_6_MONTHS
    change = {name: (end / start - 1) * 100 for name, start, end in rows(conn, """
        SELECT p.name,
               SUM(CASE WHEN s.month = ? THEN s.revenue_bdt END),
               SUM(CASE WHEN s.month = ? THEN s.revenue_bdt END)
        FROM sales s JOIN products p ON p.id = s.product_id GROUP BY p.name""", (first, last))}
    assert -14 <= change["Tiles"] <= -10
    assert all(c > -5 for name, c in change.items() if name != "Tiles"), change
    falling = truth["P4_falling_products_last_6_months"]["falling_products"]
    assert [f["product"] for f in falling] == ["Tiles"]


def test_p5_p7_exactly_five_planted_po_violations(conn, truth):
    rank = {"Manager": 1, "Head of Division": 2, "Director": 3}
    approval, quotes = [], []
    for po_id, amount, role, n_quotes in rows(conn, """
            SELECT id, amount_bdt, approved_by_role, quotations_received
            FROM purchase_orders ORDER BY id"""):
        if rank[role] < rank[required_approver(amount)]:
            approval.append(po_id)
            assert amount > 500_000 and role == "Manager"  # P5 shape
        if amount > 200_000 and n_quotes < 3:
            quotes.append(po_id)
            assert role == required_approver(amount)      # P7: approver is correct
    assert len(approval) == 3 and len(quotes) == 2 and not set(approval) & set(quotes)
    po_truth = truth["P5_P7_purchase_order_violations"]
    assert po_truth["approval_level_ids"] == approval
    assert po_truth["three_quotations_ids"] == quotes
    assert po_truth["total_violations"] == 5


def test_p6_chattogram_is_top_textiles_region(conn, truth):
    ranking = rows(conn, """
        SELECT r.name, SUM(s.revenue_bdt) AS revenue FROM sales s
        JOIN products p ON p.id = s.product_id JOIN regions r ON r.id = s.region_id
        WHERE p.division_id = 2 GROUP BY r.name ORDER BY revenue DESC""")
    assert ranking[0][0] == "Chattogram"
    assert truth["P6_textiles_top_region"]["top_region"] == "Chattogram"


# ---------------------------------------------------------------- policy documents

POLICY_FILES = ["procurement_policy.md", "travel_expense_policy.md", "leave_policy.md"]


@pytest.mark.parametrize("filename", POLICY_FILES)
def test_policy_documents_have_numbered_sections(filename):
    text = (config.POLICIES_DIR / filename).read_text(encoding="utf-8")
    sections = re.findall(r"^## Section (\d+)\. ", text, flags=re.MULTILINE)
    assert sections == [str(i) for i in range(1, len(sections) + 1)] and len(sections) >= 6
    assert re.search(r"^\*\*\d+\.\d+ ", text, flags=re.MULTILINE)  # numbered subsections
    assert "Nobo Industries Ltd." in text and "Fictional" in text
    assert 450 <= len(text.split()) <= 1200  # about 1-2 pages


def test_procurement_policy_matches_the_data_rules():
    text = (config.POLICIES_DIR / "procurement_policy.md").read_text(encoding="utf-8")
    assert "| Up to 1,00,000 | Manager |" in text
    assert "| 1,00,001 to 5,00,000 | Head of Division |" in text
    assert "| Above 5,00,000 | Director |" in text
    assert "above BDT 2,00,000, at least three written quotations" in text


# ----------------------------------------------------------------------------- every procurement rule, plain SQL

LEVEL = "CASE {col} WHEN 'Manager' THEN 1 WHEN 'Head of Division' THEN 2 ELSE 3 END"
REQUIRED = "CASE WHEN {amount} <= 100000 THEN 1 WHEN {amount} <= 500000 THEN 2 ELSE 3 END"


def test_only_planted_pos_break_any_checkable_procurement_rule(conn, truth):
    """Sections 3.1/3.3 (approver level), 4.1 (quotations) and 3.4 (no splitting: orders to the
    same vendor within 30 days count as one order) checked with SQL, independent of the generator."""
    po = truth["P5_P7_purchase_order_violations"]
    level = rows(conn, f"SELECT id FROM purchase_orders WHERE {LEVEL.format(col='approved_by_role')} "
                       f"< {REQUIRED.format(amount='amount_bdt')} ORDER BY id")
    quotes = rows(conn, "SELECT id FROM purchase_orders WHERE amount_bdt > 200000 AND quotations_received < 3 "
                        "ORDER BY id")
    split = rows(conn, f"""
        SELECT o.id FROM purchase_orders o JOIN purchase_orders r
          ON r.vendor = o.vendor AND ABS(julianday(r.order_date) - julianday(o.order_date)) <= 30
        GROUP BY o.id
        HAVING COUNT(*) > 1 AND {LEVEL.format(col='o.approved_by_role')} < {REQUIRED.format(amount='SUM(r.amount_bdt)')}
        ORDER BY o.id""")
    assert [r[0] for r in level] == po["approval_level_ids"] == [61, 113, 169]
    assert [r[0] for r in quotes] == po["three_quotations_ids"] == [81, 152]
    # A related-orders finding may only be a P5 order (it already needs a Director on its own).
    assert {r[0] for r in split} <= set(po["approval_level_ids"])


def test_generator_checks_each_rule_and_fixes_split_orders():
    from scripts.generate_data import apply_no_splitting, check_po_rules, po_rule_violations
    # Two orders to one vendor 10 days apart: 3,00,000 + 2,50,000 = 5,50,000 together -> Director.
    rows_ = [(1, "2026-01-01", 1, "V", 300_000.0, "Head of Division", 3),
             (2, "2026-01-11", 1, "V", 250_000.0, "Head of Division", 3),
             (3, "2026-03-01", 1, "V", 90_000.0, "Manager", 1)]          # 49 days later: not related
    assert po_rule_violations(rows_)["3.4"] == {1, 2}
    assert check_po_rules(rows_, set(), set()) == ["3.4 no splitting: related orders below their combined level [1, 2] (not planted)"]
    fixed = apply_no_splitting(rows_, planted_ids=set())
    assert [r[5] for r in fixed] == ["Director", "Director", "Manager"] and check_po_rules(fixed, set(), set()) == []
    assert apply_no_splitting(rows_, planted_ids={1, 2}) == rows_                 # planted orders are never changed
    bad = [(4, "2026-05-01", 2, "W", 700_000.0, "Manager", 3), (5, "2026-05-01", 2, "X", 300_000.0, "Head of Division", 2)]
    problems = check_po_rules(bad, set(), set())
    assert [p.split(":")[0] for p in problems] == ["3.1 approval limits", "3.3 own limit", "4.1 three quotations"]

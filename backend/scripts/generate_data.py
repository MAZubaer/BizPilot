"""Generate the fictional Nobo Industries database and its ground truth (milestone M1).

Run from backend/:   python -m scripts.generate_data

Creates
  data/nobo.db            SQLite database with the schema in PLAN.md section 5
  data/ground_truth.json  answers for patterns P1-P7, computed FROM the database

All data is fictional. A fixed seed makes every run identical. After writing the
database the script re-reads it (read-only), computes the ground truth by applying
the rules in code, and checks every pattern. If anything is missing, or there is an
unplanned policy violation, it prints why and exits with an error. Every procurement rule
that can be checked from purchase_orders (Sections 3.1, 3.3, 3.4 and 4.1) is checked
separately: only the 5 planted POs may break any of them.
"""

import json
import math
import random
import sqlite3
import sys
from datetime import date, timedelta

import numpy as np
import pandas as pd

from app import config
from app.periods import data_months, last_full_quarter

SEED = 42

# --------------------------------------------------------------------------------------
# Master data
# --------------------------------------------------------------------------------------
DIVISIONS = {1: "Building Materials", 2: "Textiles", 3: "Consumer Goods"}
REGIONS = {1: "Dhaka", 2: "Chattogram", 3: "Khulna", 4: "Sylhet"}

# id: (name, division_id, unit, unit_price_bdt, units sold nationwide in Jan 2025, monthly growth)
PRODUCTS = {
    1: ("Cement", 1, "bag", 540, 260_000, 0.004),        # 50 kg bag
    2: ("Steel Rods", 1, "ton", 92_000, 1_500, 0.003),
    3: ("Tiles", 1, "box", 1_150, 70_000, 0.0),           # P4 decline is applied separately
    4: ("Cotton Yarn", 2, "kg", 420, 180_000, 0.002),
    5: ("Denim Fabric", 2, "metre", 380, 250_000, 0.003),
    6: ("Knit Fabric", 2, "kg", 560, 140_000, 0.002),
    7: ("Biscuits", 3, "carton", 720, 90_000, 0.015),     # P3: Consumer Goods +1.5% per month
    8: ("Soap", 3, "carton", 2_300, 30_000, 0.015),
    9: ("Edible Oil", 3, "litre", 185, 450_000, 0.015),
}

# Share of each division's sales by region (each row sums to 1).
REGION_SHARE = {
    1: {1: 0.38, 2: 0.27, 3: 0.20, 4: 0.15},
    2: {1: 0.32, 2: 0.40, 3: 0.16, 4: 0.12},  # P6: Chattogram (garment hub) leads Textiles
    3: {1: 0.36, 2: 0.26, 3: 0.20, 4: 0.18},
}

# --------------------------------------------------------------------------------------
# Planted patterns
# --------------------------------------------------------------------------------------
# P1: Khulna / Building Materials misses last quarter's target by about 18%.
P1_DIVISION, P1_REGION = 1, 3
P1_ATTAINMENT = 0.82
OTHER_Q3_ATTAINMENT = (1.01, 1.07)  # all other pairs: inside the required 100-108% band

# P2: Textiles peak in the two months before Eid al-Fitr (hard-coded).
TEXTILES_DIVISION = 2
TEXTILES_EID_BOOST = {"2025-02": 1.45, "2025-03": 1.60, "2026-02": 1.50, "2026-03": 1.65}

# P4: Tiles fall about 12% from the first to the last of the last 6 months.
TILES_PRODUCT = 3
TILES_DECLINE_PER_MONTH = 0.024  # factor 1.00, 0.976, ... 0.88 over 6 months
FALLING_THRESHOLD_PCT = config.FALLING_THRESHOLD_PCT  # "falling" = lost more than 5% in the window

ROW_NOISE = 0.04            # +/-4% random noise per sales row, so charts look natural
REALISED_PRICE = (0.97, 1.02)  # discounts and price changes around the list price

# --------------------------------------------------------------------------------------
# Procurement policy rules (must match data/policies/procurement_policy.md)
# --------------------------------------------------------------------------------------
ROLE_RANK = {"Manager": 1, "Head of Division": 2, "Director": 3}
MANAGER_LIMIT_BDT = 100_000        # Section 3.1: up to BDT 1,00,000 -> Manager
HEAD_LIMIT_BDT = 500_000           # Section 3.1: up to BDT 5,00,000 -> Head of Division
QUOTATION_THRESHOLD_BDT = 200_000  # Section 4.1: above BDT 2,00,000 -> three quotations
MIN_QUOTATIONS = 3
SPLIT_WINDOW_DAYS = 30             # Section 3.4: same vendor within 30 days = one order

N_PURCHASE_ORDERS = 200

VENDORS = {  # fictional vendor names
    1: ["Kashbon Clinker Supply", "Tarabari Machinery Works", "Bokfool Electricals",
        "Shonali Spare Parts", "Kadamtali Freight Lines", "Palash Engineering Works"],
    2: ["Krishnochura Dye House", "Shimul Cotton Traders", "Nilkantha Packaging",
        "Moyna Garment Accessories", "Hijol Machinery Services", "Dolonchapa Chemicals"],
    3: ["Kamini Food Ingredients", "Doyel Flexible Packaging", "Champa Oil Importers",
        "Mohua Fragrances", "Shalik Logistics", "Hasnahena Print and Label"],
}

# P5: above BDT 5,00,000 but approved only by a Manager (Director needed). Quotations are fine.
# P7: above BDT 2,00,000 with fewer than 3 quotations. The approver is correct.
PLANTED_POS = [
    ("P5", "2025-08-14", 1, "Tarabari Machinery Works", 685_000, "Manager", 3),
    ("P5", "2026-03-09", 2, "Hijol Machinery Services", 1_240_000, "Manager", 4),
    ("P5", "2026-08-21", 3, "Doyel Flexible Packaging", 795_500, "Manager", 3),
    ("P7", "2025-11-05", 2, "Shimul Cotton Traders", 320_000, "Head of Division", 2),
    ("P7", "2026-07-16", 3, "Champa Oil Importers", 445_000, "Head of Division", 1),
]

SCHEMA = """
CREATE TABLE divisions (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL
);

CREATE TABLE products (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  division_id INTEGER NOT NULL REFERENCES divisions(id),
  unit TEXT NOT NULL,              -- bag, ton, box, kg, metre, carton, litre
  unit_price_bdt REAL NOT NULL
);

CREATE TABLE regions (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL
);

CREATE TABLE sales (
  id INTEGER PRIMARY KEY,
  month TEXT NOT NULL,             -- 'YYYY-MM'
  product_id INTEGER NOT NULL REFERENCES products(id),
  region_id INTEGER NOT NULL REFERENCES regions(id),
  units_sold INTEGER NOT NULL,
  revenue_bdt REAL NOT NULL
);

CREATE TABLE targets (
  id INTEGER PRIMARY KEY,
  month TEXT NOT NULL,
  division_id INTEGER NOT NULL REFERENCES divisions(id),
  region_id INTEGER NOT NULL REFERENCES regions(id),
  target_revenue_bdt REAL NOT NULL
);

CREATE TABLE purchase_orders (
  id INTEGER PRIMARY KEY,
  order_date TEXT NOT NULL,        -- 'YYYY-MM-DD'
  division_id INTEGER NOT NULL REFERENCES divisions(id),
  vendor TEXT NOT NULL,
  amount_bdt REAL NOT NULL,
  approved_by_role TEXT NOT NULL,  -- 'Manager', 'Head of Division', 'Director'
  quotations_received INTEGER NOT NULL  -- number of vendor quotations collected
);
"""


# --------------------------------------------------------------------------------------
# Procurement rules (used for generating compliant POs AND for finding violations)
# --------------------------------------------------------------------------------------
def required_approver(amount_bdt: float) -> str:
    if amount_bdt <= MANAGER_LIMIT_BDT:
        return "Manager"
    if amount_bdt <= HEAD_LIMIT_BDT:
        return "Head of Division"
    return "Director"


def po_rules_broken(amount_bdt: float, approved_by_role: str, quotations: int) -> list[str]:
    """Return the policy rules this purchase order breaks (empty list = compliant)."""
    broken = []
    # A higher role may approve (Section 3.3); a lower role may not.
    if ROLE_RANK[approved_by_role] < ROLE_RANK[required_approver(amount_bdt)]:
        broken.append("approval_level")
    if amount_bdt > QUOTATION_THRESHOLD_BDT and quotations < MIN_QUOTATIONS:
        broken.append("three_quotations")
    return broken


def related_orders(rows: list[tuple]) -> list[list[tuple]]:
    """Section 3.4: chains of orders to the same vendor, each within 30 days of the one before.
    This is the strictest reading of "related orders within 30 days": every order's +-30-day
    window and every same-month group lies inside one chain. rows: (id, date, division_id,
    vendor, amount, role, quotations)."""
    chains, last = [], None
    for row in sorted(rows, key=lambda r: (r[3], r[1], r[0])):
        if last and last[3] == row[3] and \
                (date.fromisoformat(row[1]) - date.fromisoformat(last[1])).days <= SPLIT_WINDOW_DAYS:
            chains[-1].append(row)
        else:
            chains.append([row])
        last = row
    return chains


def po_rule_violations(rows: list[tuple]) -> dict[str, set[int]]:
    """Every rule that can be checked from purchase_orders -> ids of the orders that break it."""
    own_limit = {"Manager": MANAGER_LIMIT_BDT, "Head of Division": HEAD_LIMIT_BDT, "Director": math.inf}
    found = {"3.1": set(), "3.3": set(), "3.4": set(), "4.1": set()}
    for po_id, _date, _div, _vendor, amount, role, quotations in rows:
        if ROLE_RANK[role] < ROLE_RANK[required_approver(amount)]:
            found["3.1"].add(po_id)            # approver below the level for the order value
        if amount > own_limit[role]:
            found["3.3"].add(po_id)            # approved above the approver's own limit
        if amount > QUOTATION_THRESHOLD_BDT and quotations < MIN_QUOTATIONS:
            found["4.1"].add(po_id)            # fewer than three quotations
    for chain in related_orders(rows):         # related orders below their combined level
        needed = ROLE_RANK[required_approver(sum(r[4] for r in chain))]
        if len(chain) > 1:
            found["3.4"] |= {r[0] for r in chain if ROLE_RANK[r[5]] < needed}
    return found


def apply_no_splitting(rows: list[tuple], planted_ids: set[int]) -> list[tuple]:
    """Raise the approver of every non-planted order to the level its related orders need
    together (Section 3.4; a higher approver is allowed by Section 3.3). Draws no random
    numbers, so dates, amounts, quotations and ids stay exactly the same."""
    role_for = {}
    for chain in related_orders(rows):
        needed = required_approver(sum(r[4] for r in chain))
        for r in chain:
            if r[0] not in planted_ids and ROLE_RANK[r[5]] < ROLE_RANK[needed]:
                role_for[r[0]] = needed
    return [(*r[:5], role_for.get(r[0], r[5]), r[6]) for r in rows]


# --------------------------------------------------------------------------------------
# Generators
# --------------------------------------------------------------------------------------
def expected_units(pid: int, rid: int, months: list[str], t: int, q_months: list[str]) -> float:
    """Noise-free units for one sales row (month index t), with every planted pattern applied."""
    _name, div, _unit, _price, base_units, growth = PRODUCTS[pid]
    month, last6 = months[t], months[-6:]
    units = base_units * REGION_SHARE[div][rid] * (1 + growth) ** t
    if div == TEXTILES_DIVISION:
        units *= TEXTILES_EID_BOOST.get(month, 1.0)                 # P2
    if pid == TILES_PRODUCT and month in last6:
        units *= 1 - TILES_DECLINE_PER_MONTH * last6.index(month)  # P4
    if (div, rid) == (P1_DIVISION, P1_REGION) and month in q_months:
        units *= P1_ATTAINMENT                                      # P1
    return units


def generate_sales(rng: random.Random, months: list[str], q_months: list[str]) -> list[tuple]:
    """One row per month x product x region: (month, product_id, region_id, units, revenue)."""
    rows = []
    for t, month in enumerate(months):
        for pid, (_name, _div, _unit, price, _base, _growth) in PRODUCTS.items():
            for rid in REGIONS:
                noise = rng.uniform(1 - ROW_NOISE, 1 + ROW_NOISE)
                units = round(expected_units(pid, rid, months, t, q_months) * noise)
                revenue = round(units * price * rng.uniform(*REALISED_PRICE))
                rows.append([month, pid, rid, units, float(revenue)])
    calibrate_tiles(rng, rows, months, q_months)
    return [tuple(row) for row in rows]


def calibrate_tiles(rng: random.Random, rows: list[list], months: list[str],
                    q_months: list[str]) -> None:
    """Make P4 visible at national level: per-row noise alone can hide or exaggerate a 12% trend.

    For each of the last 6 months, rescale the Tiles rows so the national revenue equals the
    noise-free value (decline included) within +/-1%. Region-level noise is kept.
    """
    price = PRODUCTS[TILES_PRODUCT][3]
    for t in range(len(months) - 6, len(months)):
        tile_rows = [r for r in rows if r[0] == months[t] and r[1] == TILES_PRODUCT]
        planned = price * sum(expected_units(TILES_PRODUCT, r[2], months, t, q_months)
                              for r in tile_rows)
        scale = planned * rng.uniform(0.99, 1.01) / sum(r[4] for r in tile_rows)
        for r in tile_rows:
            r[3] = round(r[3] * scale)
            r[4] = float(round(r[4] * scale))


def generate_targets(rng: random.Random, sales: list[tuple], months: list[str],
                     q_months: list[str]) -> list[tuple]:
    """Monthly revenue targets per division x region: (month, division_id, region_id, target).

    Targets are set from actual revenue and a chosen attainment. For last quarter the
    attainment over the 3 months is fixed exactly (P1); other months vary between 94% and 108%.
    """
    actual: dict[tuple, float] = {}
    for month, pid, rid, _units, revenue in sales:
        key = (month, PRODUCTS[pid][1], rid)
        actual[key] = actual.get(key, 0.0) + revenue

    rows = []
    for div in DIVISIONS:
        for rid in REGIONS:
            if (div, rid) == (P1_DIVISION, P1_REGION):
                q_attainment = P1_ATTAINMENT
            else:
                q_attainment = rng.uniform(*OTHER_Q3_ATTAINMENT)
            # Last quarter: jitter each month, then rescale so the quarter hits q_attainment.
            q_actual = [actual[(m, div, rid)] for m in q_months]
            raw = [a / (q_attainment * rng.uniform(0.97, 1.03)) for a in q_actual]
            scale = sum(q_actual) / q_attainment / sum(raw)
            q_targets = {m: r * scale for m, r in zip(q_months, raw)}

            for month in months:
                if month in q_targets:
                    target = q_targets[month]
                else:
                    target = actual[(month, div, rid)] / rng.uniform(0.94, 1.08)
                rows.append((month, div, rid, float(round(target, -5))))  # whole lakh taka
    rows.sort()
    return rows


def random_po_amount(rng: random.Random) -> float:
    """Log-uniform BDT 10,000 to 25,00,000: many small orders, fewer large ones."""
    amount = round(math.exp(rng.uniform(math.log(10_000), math.log(2_500_000))), -2)
    if amount in (MANAGER_LIMIT_BDT, QUOTATION_THRESHOLD_BDT, HEAD_LIMIT_BDT):
        amount += 500  # stay clear of the exact thresholds
    return float(amount)


def generate_purchase_orders(rng: random.Random) -> tuple[list[tuple], set[int], set[int]]:
    """Return (rows, P5 ids, P7 ids). Every non-planted PO is fully compliant."""
    start = date.fromisoformat(config.DATA_START_MONTH + "-01")
    n_days = (config.AS_OF_DATE - start).days
    orders = []
    for _ in range(N_PURCHASE_ORDERS - len(PLANTED_POS)):
        div = rng.choice(list(DIVISIONS))
        amount = random_po_amount(rng)
        quotations = rng.randint(3, 5) if amount > QUOTATION_THRESHOLD_BDT else rng.randint(1, 3)
        order_date = (start + timedelta(days=rng.randint(0, n_days))).isoformat()
        orders.append((order_date, div, rng.choice(VENDORS[div]), amount,
                       required_approver(amount), quotations, None))
    for pattern, order_date, div, vendor, amount, role, quotations in PLANTED_POS:
        orders.append((order_date, div, vendor, float(amount), role, quotations, pattern))

    orders.sort(key=lambda o: (o[0], o[2], o[3]))  # ids follow date order, like a real system
    rows, p5_ids, p7_ids = [], set(), set()
    for po_id, (order_date, div, vendor, amount, role, quotations, pattern) in enumerate(orders, 1):
        rows.append((po_id, order_date, div, vendor, amount, role, quotations))
        if pattern == "P5":
            p5_ids.add(po_id)
        elif pattern == "P7":
            p7_ids.add(po_id)
    return apply_no_splitting(rows, p5_ids | p7_ids), p5_ids, p7_ids


def write_db(sales: list[tuple], targets: list[tuple], pos: list[tuple]) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.DB_PATH.unlink(missing_ok=True)  # always rebuild from scratch
    conn = sqlite3.connect(config.DB_PATH)
    try:
        conn.executescript(SCHEMA)
        conn.executemany("INSERT INTO divisions VALUES (?, ?)", DIVISIONS.items())
        conn.executemany("INSERT INTO regions VALUES (?, ?)", REGIONS.items())
        conn.executemany(
            "INSERT INTO products VALUES (?, ?, ?, ?, ?)",
            [(pid, name, div, unit, float(price))
             for pid, (name, div, unit, price, _base, _growth) in PRODUCTS.items()],
        )
        conn.executemany(
            "INSERT INTO sales (month, product_id, region_id, units_sold, revenue_bdt) "
            "VALUES (?, ?, ?, ?, ?)", sales)
        conn.executemany(
            "INSERT INTO targets (month, division_id, region_id, target_revenue_bdt) "
            "VALUES (?, ?, ?, ?)", targets)
        conn.executemany("INSERT INTO purchase_orders VALUES (?, ?, ?, ?, ?, ?, ?)", pos)
        conn.commit()
    finally:
        conn.close()


def connect_read_only() -> sqlite3.Connection:
    return sqlite3.connect(f"{config.DB_PATH.as_uri()}?mode=ro", uri=True)


# --------------------------------------------------------------------------------------
# Ground truth: computed from the database, never written by hand
# --------------------------------------------------------------------------------------
SALES_SQL = """
SELECT s.month, p.name AS product, d.name AS division, r.name AS region,
       s.units_sold, s.revenue_bdt
FROM sales s
JOIN products p ON p.id = s.product_id
JOIN divisions d ON d.id = p.division_id
JOIN regions r ON r.id = s.region_id
"""
TARGETS_SQL = """
SELECT t.month, d.name AS division, r.name AS region, t.target_revenue_bdt
FROM targets t
JOIN divisions d ON d.id = t.division_id
JOIN regions r ON r.id = t.region_id
"""
PO_SQL = """
SELECT po.id, po.order_date, d.name AS division, po.vendor, po.amount_bdt,
       po.approved_by_role, po.quotations_received
FROM purchase_orders po JOIN divisions d ON d.id = po.division_id
ORDER BY po.id
"""


def bdt(x) -> int:
    return int(round(float(x)))


def pct(x) -> float:
    return round(float(x), 2)


def p1_target_miss(sales, targets, label, q_months) -> dict:
    actual = sales[sales.month.isin(q_months)].groupby(["division", "region"]).revenue_bdt.sum()
    target = (targets[targets.month.isin(q_months)]
              .groupby(["division", "region"]).target_revenue_bdt.sum())
    pairs = []
    for division in DIVISIONS.values():
        for region in REGIONS.values():
            rev, tgt = actual[(division, region)], target[(division, region)]
            pairs.append({"division": division, "region": region, "revenue_bdt": bdt(rev),
                          "target_bdt": bdt(tgt), "attainment_pct": pct(rev / tgt * 100)})
    missed = [{**p, "shortfall_bdt": p["target_bdt"] - p["revenue_bdt"],
               "shortfall_pct": pct(100 - p["revenue_bdt"] / p["target_bdt"] * 100)}
              for p in pairs if p["revenue_bdt"] < p["target_bdt"]]
    return {"quarter": label, "months": q_months, "missed_targets": missed, "all_pairs": pairs}


def p2_textiles_peaks(sales) -> dict:
    tex = sales[sales.division == "Textiles"].groupby("month").revenue_bdt.sum()
    top2 = {}
    for year in sorted({m[:4] for m in tex.index}):
        top2[year] = sorted(tex[tex.index.str.startswith(year)].nlargest(2).index)
    peak_months = [m for months in top2.values() for m in months]
    uplift = tex[peak_months].mean() / tex.drop(peak_months).mean() - 1
    return {
        "top_2_months_by_year": top2,
        "peak_vs_other_months_pct": pct(uplift * 100),
        "monthly_revenue_bdt": {m: bdt(v) for m, v in tex.items()},
    }


def p3_consumer_growth(sales) -> dict:
    cg = sales[sales.division == "Consumer Goods"].groupby("month").revenue_bdt.sum().sort_index()
    slope = np.polyfit(np.arange(len(cg)), np.log(cg.to_numpy()), 1)[0]  # log-linear trend
    cmgr = (cg.iloc[-1] / cg.iloc[0]) ** (1 / (len(cg) - 1)) - 1
    return {
        "monthly_growth_pct_trend_fit": pct((math.exp(slope) - 1) * 100),
        "monthly_growth_pct_first_to_last": pct(cmgr * 100),
        "first_month": cg.index[0], "first_month_revenue_bdt": bdt(cg.iloc[0]),
        "last_month": cg.index[-1], "last_month_revenue_bdt": bdt(cg.iloc[-1]),
    }


def p4_falling_products(sales, last6) -> dict:
    by_product = (sales[sales.month.isin(last6)]
                  .pivot_table(index="product", columns="month", values="revenue_bdt", aggfunc="sum"))
    change = (by_product[last6[-1]] / by_product[last6[0]] - 1) * 100
    falling = [{"product": product,
                "start_revenue_bdt": bdt(by_product.loc[product, last6[0]]),
                "end_revenue_bdt": bdt(by_product.loc[product, last6[-1]]),
                "change_pct": pct(change[product]),
                "monthly_revenue_bdt": {m: bdt(by_product.loc[product, m]) for m in last6}}
               for product in change.index if change[product] < FALLING_THRESHOLD_PCT]
    return {
        "months": last6,
        "definition": f"revenue change from {last6[0]} to {last6[-1]}; falling if below "
                      f"{FALLING_THRESHOLD_PCT}%",
        "falling_products": falling,
        "change_pct_by_product": {p: pct(c) for p, c in change.sort_values().items()},
    }


def p5_p7_po_violations(pos) -> dict:
    violations = []
    for po in pos.itertuples():
        broken = po_rules_broken(po.amount_bdt, po.approved_by_role, po.quotations_received)
        if broken:
            violations.append({
                "po_id": int(po.id), "order_date": po.order_date, "division": po.division,
                "vendor": po.vendor, "amount_bdt": bdt(po.amount_bdt),
                "approved_by_role": po.approved_by_role,
                "required_approver": required_approver(po.amount_bdt),
                "quotations_received": int(po.quotations_received), "rules_broken": broken,
            })
    return {
        "total_violations": len(violations),
        "approval_level_ids": [v["po_id"] for v in violations if "approval_level" in v["rules_broken"]],
        "three_quotations_ids": [v["po_id"] for v in violations if "three_quotations" in v["rules_broken"]],
        "violations": violations,
    }


def p6_textiles_top_region(sales) -> dict:
    tex = sales[sales.division == "Textiles"]
    overall = tex.groupby("region").revenue_bdt.sum().sort_values(ascending=False)
    by_year = {year: tex[tex.month.str.startswith(year)].groupby("region").revenue_bdt.sum().idxmax()
               for year in sorted({m[:4] for m in tex.month})}
    return {
        "top_region": overall.index[0],
        "top_region_by_year": by_year,
        "revenue_by_region_bdt": {r: bdt(v) for r, v in overall.items()},
    }


def compute_ground_truth(conn: sqlite3.Connection) -> dict:
    sales = pd.read_sql_query(SALES_SQL, conn)
    targets = pd.read_sql_query(TARGETS_SQL, conn)
    pos = pd.read_sql_query(PO_SQL, conn)
    months = sorted(sales.month.unique())
    label, q_months = last_full_quarter(config.AS_OF_DATE)
    row_counts = {table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                  for table in ("divisions", "products", "regions", "sales", "targets",
                                "purchase_orders")}
    return {
        "generated_by": "backend/scripts/generate_data.py",
        "seed": SEED,
        "as_of_date": config.AS_OF_DATE.isoformat(),
        "data_period": {"first_month": months[0], "last_month": months[-1], "months": len(months)},
        "row_counts": row_counts,
        "P1_target_miss_last_quarter": p1_target_miss(sales, targets, label, q_months),
        "P2_textiles_eid_peaks": p2_textiles_peaks(sales),
        "P3_consumer_goods_growth": p3_consumer_growth(sales),
        "P4_falling_products_last_6_months": p4_falling_products(sales, months[-6:]),
        "P5_P7_purchase_order_violations": p5_p7_po_violations(pos),
        "P6_textiles_top_region": p6_textiles_top_region(sales),
    }


# --------------------------------------------------------------------------------------
# Pattern checks
# --------------------------------------------------------------------------------------
def check_patterns(gt: dict, p5_ids: set[int], p7_ids: set[int]) -> list[str]:
    """Return a list of problems (empty = every pattern is present and nothing extra)."""
    problems = []
    n = gt["data_period"]["months"]
    expected_counts = {"divisions": 3, "products": 9, "regions": 4, "sales": 9 * 4 * n,
                       "targets": 3 * 4 * n, "purchase_orders": N_PURCHASE_ORDERS}
    if gt["row_counts"] != expected_counts:
        problems.append(f"row counts {gt['row_counts']} != expected {expected_counts}")

    p1 = gt["P1_target_miss_last_quarter"]
    missed = [(m["division"], m["region"]) for m in p1["missed_targets"]]
    if missed != [("Building Materials", "Khulna")]:
        problems.append(f"P1: expected only Building Materials/Khulna to miss, got {missed}")
    for pair in p1["all_pairs"]:
        att = pair["attainment_pct"]
        if (pair["division"], pair["region"]) == ("Building Materials", "Khulna"):
            if not 80 <= att <= 84:
                problems.append(f"P1: Khulna attainment {att}% is not about 82% (18% below)")
        elif not 100 <= att <= 108:
            problems.append(f"P1: {pair['division']}/{pair['region']} at {att}%, outside 100-108%")

    for year, top2 in gt["P2_textiles_eid_peaks"]["top_2_months_by_year"].items():
        if top2 != [f"{year}-02", f"{year}-03"]:
            problems.append(f"P2: Textiles top months in {year} are {top2}, expected Feb and Mar")

    growth = gt["P3_consumer_goods_growth"]["monthly_growth_pct_trend_fit"]
    if not 1.3 <= growth <= 1.7:
        problems.append(f"P3: Consumer Goods growth {growth}%/month is not about 1.5%")

    p4 = gt["P4_falling_products_last_6_months"]
    falling = [f["product"] for f in p4["falling_products"]]
    if falling != ["Tiles"]:
        problems.append(f"P4: expected only Tiles to be falling, got {falling}")
    elif not -14 <= p4["falling_products"][0]["change_pct"] <= -10:
        problems.append(f"P4: Tiles change {p4['falling_products'][0]['change_pct']}% is not about -12%")

    po = gt["P5_P7_purchase_order_violations"]
    if set(po["approval_level_ids"]) != p5_ids:
        problems.append(f"P5: approval-level violations {po['approval_level_ids']} != planted {sorted(p5_ids)}")
    if set(po["three_quotations_ids"]) != p7_ids:
        problems.append(f"P7: quotation violations {po['three_quotations_ids']} != planted {sorted(p7_ids)}")
    if po["total_violations"] != len(p5_ids) + len(p7_ids):
        problems.append(f"P5/P7: {po['total_violations']} violations, expected exactly 5 planted ones")

    p6 = gt["P6_textiles_top_region"]
    if p6["top_region"] != "Chattogram" or set(p6["top_region_by_year"].values()) != {"Chattogram"}:
        problems.append(f"P6: Textiles top region is {p6['top_region']} {p6['top_region_by_year']}")
    return problems


def check_po_rules(rows: list[tuple], p5_ids: set[int], p7_ids: set[int]) -> list[str]:
    """One check per procurement rule, on the rows read back from nobo.db: only the planted POs
    break any rule. P5 orders already need a Director on their own, so a related-orders (3.4)
    finding may only be one of them."""
    found, problems = po_rule_violations(rows), []
    if found["3.1"] != p5_ids:
        problems.append(f"3.1 approval limits: violations {sorted(found['3.1'])} != planted P5 {sorted(p5_ids)}")
    if found["3.3"] != p5_ids:
        problems.append(f"3.3 own limit: violations {sorted(found['3.3'])} != planted P5 {sorted(p5_ids)}")
    if not found["3.4"] <= p5_ids:
        problems.append(f"3.4 no splitting: related orders below their combined level "
                        f"{sorted(found['3.4'] - p5_ids)} (not planted)")
    if found["4.1"] != p7_ids:
        problems.append(f"4.1 three quotations: violations {sorted(found['4.1'])} != planted P7 {sorted(p7_ids)}")
    return problems


# --------------------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------------------
def crore(x: float) -> str:
    return f"BDT {x / 1e7:,.2f} crore"


def print_summary(gt: dict) -> None:
    p1 = gt["P1_target_miss_last_quarter"]
    m = p1["missed_targets"][0]
    others = [p["attainment_pct"] for p in p1["all_pairs"] if p["region"] != "Khulna"
              or p["division"] != "Building Materials"]
    p2 = gt["P2_textiles_eid_peaks"]
    p3 = gt["P3_consumer_goods_growth"]
    tiles = gt["P4_falling_products_last_6_months"]["falling_products"][0]
    po = gt["P5_P7_purchase_order_violations"]
    p6 = gt["P6_textiles_top_region"]
    print(f"Row counts: {gt['row_counts']}")
    print(f"P1 {p1['quarter']}: {m['region']}/{m['division']} {crore(m['revenue_bdt'])} vs target "
          f"{crore(m['target_bdt'])} = {m['attainment_pct']}% ({m['shortfall_pct']}% short); "
          f"others {min(others)}-{max(others)}%")
    print(f"P2 Textiles top months: {p2['top_2_months_by_year']}, "
          f"{p2['peak_vs_other_months_pct']}% above other months")
    print(f"P3 Consumer Goods: {p3['monthly_growth_pct_trend_fit']}%/month (trend fit), "
          f"{crore(p3['first_month_revenue_bdt'])} -> {crore(p3['last_month_revenue_bdt'])}")
    print(f"P4 Tiles: {crore(tiles['start_revenue_bdt'])} -> {crore(tiles['end_revenue_bdt'])} "
          f"= {tiles['change_pct']}%")
    print(f"P5 approval-level violations: POs {po['approval_level_ids']}")
    print(f"P7 three-quotation violations: POs {po['three_quotations_ids']}")
    print(f"P6 Textiles top region: {p6['top_region']} (by year: {p6['top_region_by_year']})")


def main() -> None:
    rng = random.Random(SEED)
    months = data_months()
    _label, q_months = last_full_quarter(config.AS_OF_DATE)

    sales = generate_sales(rng, months, q_months)
    targets = generate_targets(rng, sales, months, q_months)
    pos, p5_ids, p7_ids = generate_purchase_orders(rng)
    write_db(sales, targets, pos)

    conn = connect_read_only()
    try:
        gt = compute_ground_truth(conn)
        po_rows = conn.execute("SELECT id, order_date, division_id, vendor, amount_bdt, approved_by_role, "
                               "quotations_received FROM purchase_orders").fetchall()
    finally:
        conn.close()

    problems = check_patterns(gt, p5_ids, p7_ids) + check_po_rules(po_rows, p5_ids, p7_ids)
    if problems:
        config.GROUND_TRUTH_PATH.unlink(missing_ok=True)  # never leave a stale ground truth
        print("PATTERN CHECK FAILED. nobo.db was written but is NOT valid:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        sys.exit(1)

    config.GROUND_TRUTH_PATH.write_text(json.dumps(gt, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {config.DB_PATH} and {config.GROUND_TRUTH_PATH}. All patterns P1-P7 OK.")
    print_summary(gt)


if __name__ == "__main__":
    main()

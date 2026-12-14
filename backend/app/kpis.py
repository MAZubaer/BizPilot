"""Home-screen KPIs (GET /api/kpis): computed from nobo.db with the existing analysis code, no LLM.

The data is static (bundled, read-only), so the result is computed once per process and cached.
Every number here also appears in ground_truth.json (tests/test_kpis.py checks that):
- revenue: previous full year and this year so far
- target_misses: last full quarter, division x region pairs below 100%, lowest first
- fastest_growth: division with the highest average monthly growth (log-linear trend), plus the
  product with the biggest fall over the last 6 months (first to last month)
- policy_breaches: purchase orders breaking rule 3.1 (approval level) or 4.1 (three quotations),
  found with the same deterministic rules the data generator asserts (app/procurement_rules.py)
- revenue_by_region: every division x region total over the whole data period
- agents: the model each agent tries first, and the fallback chain (from config.py)
"""

import functools

from app import config
from app.db import connect_sqlite_readonly
from app.periods import data_months, last_full_quarter, last_n_months
from app.procurement_rules import po_rule_violations
from app.tools.analyse import analyse, avg_monthly_growth_pct
from app.tools.common import bdt_text

PO_ROWS_SQL = ("SELECT id, order_date, division_id, vendor, amount_bdt, approved_by_role, quotations_received "
               "FROM purchase_orders ORDER BY id")
BREACH_RULES = [("3.1", "Approval level"), ("4.1", "Three quotations")]
AGENTS = [  # (id, name, role, ROLE_CHAINS key)
    ("supervisor", "Supervisor", "Plans each request", "routing"),
    ("data", "Data agent", "SQL, analysis, charts", "data"),
    ("doc", "Doc agent", "Policy search, citations", "doc"),
    ("report", "Report agent", "Drafts for approval", "report"),
]


def money(bdt: float) -> dict:
    """An amount three ways: whole BDT, crore (2 decimals) and ready-made text."""
    return {"bdt": round(bdt), "crore": round(bdt / 1e7, 2), "text": bdt_text(bdt)}


def _total(from_month: str, to_month: str) -> float:
    out = analyse({"operation": "sum", "from_month": from_month, "to_month": to_month})
    return float(sum(row["revenue_bdt"] for row in out["table"]))


def revenue() -> dict:
    last = data_months()[-1]
    year = int(last[:4])
    previous, current = (f"{year - 1}-01", f"{year - 1}-12"), (f"{year}-01", last)
    return {
        "previous": {"label": str(year - 1), "from_month": previous[0], "to_month": previous[1],
                     **money(_total(*previous))},
        "current": {"label": f"Jan - {config.AS_OF_DATE:%b} {year}", "from_month": current[0],
                    "to_month": current[1], **money(_total(*current))},
    }


def target_misses() -> dict:
    quarter, months = last_full_quarter()
    out = analyse({"operation": "compare_to_target", "from_month": months[0], "to_month": months[-1]})
    missed = [{"division": r["division"], "region": r["region"], "attainment_pct": r["attainment_pct"],
               "revenue": money(r["revenue_bdt"]), "target": money(r["target_bdt"]),
               "shortfall": money(-r["gap_bdt"])}
              for r in out["table"] if not r["met_target"]]   # the table is lowest attainment first
    return {"quarter": quarter, "months": months, "pairs": len(out["table"]), "missed": missed}


def fastest_growth() -> dict:
    months = data_months()
    trend = analyse({"operation": "trend", "group_by": ["division"],
                     "from_month": months[0], "to_month": months[-1]})
    series = [c for c in trend["columns"] if c != "month"]
    growth = {d: round(avg_monthly_growth_pct([row[d] for row in trend["table"]]), 2) for d in series}
    best = max(growth, key=growth.get)
    last6 = last_n_months(6)
    change = analyse({"operation": "growth_pct", "group_by": ["product"],
                      "from_month": last6[0], "to_month": last6[-1]})
    worst = change["table"][0]   # sorted by growth_pct, biggest fall first
    return {"division": best, "monthly_growth_pct": growth[best], "from_month": months[0],
            "to_month": months[-1], "by_division": growth,
            "falling_product": {"product": worst["product"], "change_pct": worst["growth_pct"],
                                "from_month": last6[0], "to_month": last6[-1]}}


def policy_breaches() -> dict:
    conn = connect_sqlite_readonly()
    try:
        rows = conn.execute(PO_ROWS_SQL).fetchall()
    finally:
        conn.close()
    found = po_rule_violations(rows)
    rules = [{"rule": rule, "name": name, "ids": sorted(found[rule])} for rule, name in BREACH_RULES]
    return {"count": len({i for r in rules for i in r["ids"]}), "rules": rules}


def revenue_by_region() -> dict:
    months = data_months()
    out = analyse({"operation": "sum", "group_by": ["division", "region"],
                   "from_month": months[0], "to_month": months[-1]})
    rows = sorted(out["table"], key=lambda r: (r["division"], -r["revenue_bdt"]))
    return {"from_month": months[0], "to_month": months[-1],
            "rows": [{"division": r["division"], "region": r["region"], **money(r["revenue_bdt"])} for r in rows]}


def short_model(model: str) -> str:
    return model.split("/")[-1]


def agents() -> dict:
    team = [{"id": key, "name": name, "role": role,
             "model": short_model(config.ROLE_CHAINS[chain][0][1]),
             "chain": [{"provider": p, "model": short_model(m)} for p, m in config.ROLE_CHAINS[chain]]}
            for key, name, role, chain in AGENTS]
    providers = list(dict.fromkeys(p for p, _m in config.LARGE_CHAIN))   # e.g. groq, gemini, cloudflare
    return {"team": team, "providers": providers}


@functools.lru_cache(maxsize=1)
def compute_kpis() -> dict:
    """All home-screen numbers. Cached: nobo.db never changes while the app runs."""
    months = data_months()
    return {
        "as_of_date": config.AS_OF_DATE.isoformat(),
        "data_period": {"first_month": months[0], "last_month": months[-1], "months": len(months)},
        "revenue": revenue(),
        "target_misses": target_misses(),
        "fastest_growth": fastest_growth(),
        "policy_breaches": policy_breaches(),
        "revenue_by_region": revenue_by_region(),
        "agents": agents(),
    }

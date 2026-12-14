"""Procurement policy rules that can be checked from purchase_orders alone (no LLM).

They must match data/policies/procurement_policy.md. Used by the data generator (to make every
non-planted order compliant and to assert that only the planted ones break a rule) and by
GET /api/kpis (the policy-breaches card), so both always agree.
rows: (id, order_date, division_id, vendor, amount_bdt, approved_by_role, quotations_received).
"""

import math
from datetime import date

ROLE_RANK = {"Manager": 1, "Head of Division": 2, "Director": 3}
MANAGER_LIMIT_BDT = 100_000        # Section 3.1: up to BDT 1,00,000 -> Manager
HEAD_LIMIT_BDT = 500_000           # Section 3.1: up to BDT 5,00,000 -> Head of Division
QUOTATION_THRESHOLD_BDT = 200_000  # Section 4.1: above BDT 2,00,000 -> three quotations
MIN_QUOTATIONS = 3
SPLIT_WINDOW_DAYS = 30             # Section 3.4: same vendor within 30 days = one order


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

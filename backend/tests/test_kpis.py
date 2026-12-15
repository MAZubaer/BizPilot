"""GET /api/kpis: the home-screen numbers must match ground_truth.json, never write, and be cached."""

import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from app import config, kpis, main, ratelimit
from app.procurement_rules import po_rule_violations

client = TestClient(main.app)


@pytest.fixture(scope="module")
def gt() -> dict:
    return json.loads(config.GROUND_TRUTH_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def body() -> dict:
    kpis.compute_kpis.cache_clear()
    response = client.get("/api/kpis")
    assert response.status_code == 200
    return response.json()


def test_period_and_as_of_date(body, gt):
    assert body["as_of_date"] == gt["as_of_date"] == "2026-11-30"
    assert body["data_period"] == gt["data_period"]


def test_revenue_totals_match_an_independent_sum(body):
    import sqlite3
    conn = sqlite3.connect(f"{config.DB_PATH.as_uri()}?mode=ro", uri=True)
    year = dict(conn.execute("SELECT substr(month, 1, 4), SUM(revenue_bdt) FROM sales GROUP BY 1").fetchall())
    conn.close()
    previous, current = body["revenue"]["previous"], body["revenue"]["current"]
    assert (previous["from_month"], previous["to_month"]) == ("2025-01", "2025-12")
    assert (current["from_month"], current["to_month"]) == ("2026-01", "2026-11")
    assert previous["bdt"] == round(year["2025"]) and current["bdt"] == round(year["2026"])
    assert previous["crore"] == round(year["2025"] / 1e7, 2)
    assert current["text"] == f"{current['crore']:.2f} crore ({current['bdt']:,} BDT)"   # ready to show


def test_target_misses_match_p1(body, gt):
    p1 = gt["P1_target_miss_last_quarter"]
    misses = body["target_misses"]
    assert misses["quarter"] == p1["quarter"] and misses["months"] == p1["months"]
    assert misses["pairs"] == len(p1["all_pairs"]) == 12
    assert [(m["division"], m["region"], m["attainment_pct"], m["revenue"]["bdt"], m["target"]["bdt"],
             m["shortfall"]["bdt"]) for m in misses["missed"]] == [
        (t["division"], t["region"], t["attainment_pct"], t["revenue_bdt"], t["target_bdt"], t["shortfall_bdt"])
        for t in p1["missed_targets"]]
    khulna = misses["missed"][0]
    assert (khulna["region"], khulna["attainment_pct"], khulna["shortfall"]["crore"]) == ("Khulna", 82.01, 4.04)


def test_fastest_growth_and_falling_product_match_p3_and_p4(body, gt):
    growth = body["fastest_growth"]
    assert growth["division"] == "Consumer Goods"
    assert growth["monthly_growth_pct"] == gt["P3_consumer_goods_growth"]["monthly_growth_pct_trend_fit"] == 1.49
    assert max(growth["by_division"].values()) == growth["monthly_growth_pct"]
    p4 = gt["P4_falling_products_last_6_months"]
    falling = growth["falling_product"]
    assert falling["product"] == p4["falling_products"][0]["product"] == "Tiles"
    assert falling["change_pct"] == p4["change_pct_by_product"]["Tiles"] == -12.17
    assert [falling["from_month"], falling["to_month"]] == [p4["months"][0], p4["months"][-1]]


def test_policy_breaches_match_p5_p7_and_the_generator_rules(body, gt):
    p = gt["P5_P7_purchase_order_violations"]
    breaches = body["policy_breaches"]
    assert breaches["count"] == p["total_violations"] == 5
    assert {r["rule"]: r["ids"] for r in breaches["rules"]} == {"3.1": p["approval_level_ids"],
                                                                "4.1": p["three_quotations_ids"]}
    # Same function the data generator asserts with (one copy of the rules).
    from scripts import generate_data
    assert generate_data.po_rule_violations is po_rule_violations


def test_revenue_by_region_has_every_pair_and_matches_p6(body, gt):
    rows = body["revenue_by_region"]["rows"]
    assert len(rows) == 12 and {r["division"] for r in rows} == {"Building Materials", "Textiles", "Consumer Goods"}
    textiles = {r["region"]: r["bdt"] for r in rows if r["division"] == "Textiles"}
    assert textiles == gt["P6_textiles_top_region"]["revenue_by_region_bdt"]
    assert [r["region"] for r in rows if r["division"] == "Textiles"][0] == "Chattogram"   # largest first
    assert body["revenue_by_region"]["from_month"] == "2025-01" and body["revenue_by_region"]["to_month"] == "2026-11"


def test_agents_come_from_config(body):
    team = {a["id"]: a for a in body["agents"]["team"]}
    assert list(team) == ["supervisor", "data", "doc", "report"]
    assert team["supervisor"]["model"] == config.SUPERVISOR_MODEL.split("/")[-1] == "gpt-oss-20b"
    assert team["data"]["model"] == "gpt-oss-120b" and team["report"]["model"] == "gpt-oss-120b"
    assert team["data"]["chain"][-2:] == [{"provider": "cloudflare", "model": "gpt-oss-120b"},
                                          {"provider": "gemini", "model": "gemini-3.5-flash-lite"}]
    assert team["supervisor"]["chain"][-1] == {"provider": "cloudflare", "model": "gpt-oss-120b"}
    assert body["agents"]["providers"] == ["groq", "cloudflare", "gemini"]


def test_no_llm_no_db_writes_and_cached(monkeypatch):
    from app import llm
    monkeypatch.setattr(llm, "invoke_llm", lambda *a, **k: pytest.fail("no LLM calls"))
    monkeypatch.setattr(ratelimit, "check_and_count", lambda ip: pytest.fail("GETs are not rate limited"))
    calls = []
    original = kpis.analyse
    monkeypatch.setattr(kpis, "analyse", lambda req: calls.append(req) or original(req))
    before = hashlib.sha256(config.DB_PATH.read_bytes()).hexdigest()
    kpis.compute_kpis.cache_clear()
    first = client.get("/api/kpis").json()
    computed = len(calls)
    second = client.get("/api/kpis").json()
    assert computed > 0 and len(calls) == computed           # the second request used the cache
    assert first == second and kpis.compute_kpis.cache_info().hits >= 1
    assert hashlib.sha256(config.DB_PATH.read_bytes()).hexdigest() == before


def test_errors_give_503_and_are_not_cached(monkeypatch):
    def broken():
        raise FileNotFoundError("nobo.db not found")
    kpis.compute_kpis.cache_clear()
    monkeypatch.setattr(kpis, "revenue", broken)
    response = client.get("/api/kpis")
    assert response.status_code == 503 and "unavailable" in response.json()["error"]
    assert "nobo.db" not in response.text
    monkeypatch.undo()
    assert client.get("/api/kpis").status_code == 200        # the failure was not cached

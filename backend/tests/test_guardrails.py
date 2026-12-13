"""Tests for the 'numbers must come from tool results' check."""

from app.guardrails import check_numbers, extract_numbers


def values(text):
    return [n["value"] for n in extract_numbers(text)]


def test_extracts_numbers_with_units_and_scales():
    assert values("17.99% short, BDT 4.04 crore, 2.5 lakh, 1,84,189,167 taka, -12.17%") == \
        [17.99, 40_400_000, 250_000, 184_189_167, -12.17]


def test_skips_dates_quarters_years_and_list_markers():
    assert values("In 2026-Q3 (2026-07 to 2026-09), Q3 2026, on 2026-08-21:\n1. Khulna 82%") == [82]


def test_rounded_numbers_match_tool_values():
    results = {"r1": {"table": [{"shortfall_pct": 17.99, "gap_bdt": -40410833.0}],
                      "summary": "Khulna at 82.01% (17.99% short)"}}
    checked = check_numbers("About 18% short (BDT 4.04 crore; 4 crore), 82.01%, but 85% and 3.9 crore", results)
    assert [(n["text"], n["verified"]) for n in checked] == [
        ("18%", True), ("4.04 crore", True), ("4 crore", True), ("82.01%", True),
        ("85%", False), ("3.9 crore", False)]
    assert checked[0]["source"] == "r1"


def test_time_spans_are_not_checked():
    assert values("Over the last 6 months, 11 months in a row, 2 quarters; 6 products grew 3%.") == [6, 3]

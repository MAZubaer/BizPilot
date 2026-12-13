"""Tests for the 'numbers must come from tool results' check."""

import pytest

from app.guardrails import (check_citations, check_numbers, extract_citations, extract_numbers,
                            section_matches)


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


# ----------------------------------------------------------------------------- citations (M4)


HITS = [{"doc_name": "Procurement Policy", "section": "3.1"},
        {"doc_name": "Procurement Policy", "section": "4.1a"},
        {"doc_name": "Leave Policy", "section": "5.1"}]


def test_extracts_citations_in_the_required_and_common_forms():
    text = ("A Director approves it (Procurement Policy, Section 3.1). See Procurement Policy "
            "Sections 4.1 and 4.4, Travel and Expense Policy §3.1, and Section 5.")
    assert [c["text"] for c in extract_citations(text)] == [
        "Procurement Policy, Section 3.1", "Procurement Policy, Section 4.1",
        "Procurement Policy, Section 4.4", "Travel and Expense Policy, Section 3.1", "Section 5"]
    assert extract_citations("Employees get 14 days (Leave Policy, Section 5.1). "
                             "(Leave Policy, Section 5.1)") == [
        {"text": "Leave Policy, Section 5.1", "doc_name": "Leave Policy", "section": "5.1"}]  # no duplicates


@pytest.mark.parametrize("cited, retrieved, ok", [
    ("3.1", "3.1", True), ("3.1", "3.1a", True), ("3", "3.1", True), ("3.1a", "3.1a", True),
    ("3.1", "3.10", False), ("3.1a", "3.1b", False), ("3.1", "3.2", False), ("31", "3.1", False)])
def test_section_matching(cited, retrieved, ok):
    assert section_matches(cited, retrieved) is ok


def test_citations_must_be_among_retrieved_sections():
    answer = ("Director (Procurement Policy, Section 3.1); three quotations (Procurement Policy, "
              "Section 4.1); 14 days (Leave Policy, Section 5.1); hotel (Travel and Expense Policy, "
              "Section 4.1); remote work (Remote Work Policy, Section 2); Section 3.")
    assert [(c["text"], c["verified"]) for c in check_citations(answer, HITS)] == [
        ("Procurement Policy, Section 3.1", True),
        ("Procurement Policy, Section 4.1", True),           # 4.1a was retrieved
        ("Leave Policy, Section 5.1", True),
        ("Travel and Expense Policy, Section 4.1", False),   # never retrieved
        ("Remote Work Policy, Section 2", False),            # invented document
        ("Section 3", True)]                                 # no doc name: any retrieved 3.x
    assert check_citations("The policy documents do not cover this.", HITS) == []


def test_section_and_step_labels_are_not_numbers():
    text = "Per Procurement Policy, Section 3.1 and step 2, PO 61 needed a Director (Section 4)."
    assert [n["text"] for n in extract_numbers(text)] == ["61"]

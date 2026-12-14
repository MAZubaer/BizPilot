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


# ----------------------------------------------------------------------------- Bangladeshi number forms

BDT_RESULTS = {"r1": {"total_bdt": 2_576_326_639, "po_amount": 685_000, "gap": 1_235_000, "big": 12_345_678}}


@pytest.mark.parametrize("text", [
    "257.6 crore", "257.63 crores", "BDT 2,57,63,26,639",                   # 2,576,326,639
    "6,85,000", "6.85 lakh", "6.85 lac", "Tk 6,85,000/-",                    # 685,000
    "12.4 lakh", "12.35 lakhs", "12,35,000",                                # 1,235,000 (12.4 rounds it up)
    "1,23,45,678", "1.23 crore", "123.5 lakh",                              # 12,345,678
])
def test_bangladeshi_forms_of_a_verified_number_are_accepted(text):
    [number] = check_numbers(f"The amount was {text}.", BDT_RESULTS)
    assert number["verified"], number


@pytest.mark.parametrize("text", ["258.9 crore", "6.95 lakh", "12.6 lakh", "1,24,45,678", "1.3 crore"])
def test_wrong_bangladeshi_amounts_are_still_flagged(text):
    [number] = check_numbers(f"The amount was {text}.", BDT_RESULTS)
    assert not number["verified"], number


# ----------------------------------------------------------------------------- dashes and comma grouping

@pytest.mark.parametrize("dash", ["‐", "‑", "‒", "–", "—"])
def test_dates_with_special_hyphens_are_skipped_like_dates(dash):
    """Models often write dates with a non-breaking hyphen: 2025‑11‑05 is a date, not 11 and 05."""
    assert values(f"PO #81 ({dash.join(['2025', '11', '05'])}) and 2026{dash}07") == [81]
    assert check_numbers(f"PO 152 ({dash.join(['2026', '07', '16'])})", {"r1": {"id": 152}})[0]["verified"]


def test_broken_comma_grouping_is_never_verified():
    results = {"r1": {"peak_bdt": 424765678}}
    checked = check_numbers("Peak 4,24,76,5,678 BDT; also 42,47,65,678 BDT and 424,765,678 BDT.", results)
    assert [(n["text"], n["verified"]) for n in checked] == [
        ("4,24,76,5,678", False),           # same digits, but neither Indian nor Western grouping
        ("42,47,65,678", True), ("424,765,678", True)]
    assert [n["bad_grouping"] for n in extract_numbers("6,85,000 1,000 81,152 12,3,456 1,2345")] == \
        [False, False, False, True, True]

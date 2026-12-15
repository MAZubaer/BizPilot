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


# ----------------------------------------------------------------------------- record ids

from app.agents.evidence import check_text                                      # noqa: E402
from app.guardrails import check_ids, extract_id_refs, unverified_values       # noqa: E402

# What the model was shown: one purchase order row (PO 113). 114 is in the results, but as a
# count, not as an id, so check_numbers alone would accept "PO 114".
SHOWN_113 = {"r1": {"result_id": "r1", "sql": "SELECT id, amount_bdt, approved_by_role, 114 AS n FROM "
                    "purchase_orders WHERE id = 113", "truncated": False, "rows_shown": 1, "total_rows": 1,
                    "rows": [{"id": 113, "amount_bdt": 1240000.0, "approved_by_role": "Manager", "n": 114}]}}


@pytest.mark.parametrize("text, refs", [
    ("PO 113 broke 3.1", ["PO 113"]),
    ("POs 61, 113 and 169 were late", ["PO 61", "PO 113", "PO 169"]),
    ("Purchase orders PO 61, PO 114, and PO 169", ["PO 61", "PO 114", "PO 169"]),
    ("order #113 and purchase order no. 7", ["order 113", "PO 7"]),
    ("ID 113; ID: 5; see #113", ["ID 113", "ID 5", "#113"]),
])
def test_record_references_are_found_in_common_forms(text, refs):
    assert [r["text"] for r in extract_id_refs(text)] == refs


@pytest.mark.parametrize("text", [
    "an order of BDT 6,85,000", "orders above BDT 5,00,000", "PO amounts of 12.4 lakh",
    "orders in 2026-07", "in order to approve", "the #1 product", "Section 3.1 of the policy"])
def test_amounts_dates_and_ranks_are_not_record_ids(text):
    assert extract_id_refs(text) == []


def test_wrong_record_id_is_flagged_even_when_the_number_is_in_the_results():
    answer = "PO 114 (BDT 12.4 lakh) was approved by a Manager."
    assert all(n["verified"] for n in check_numbers(answer, SHOWN_113))      # the old check passes it
    assert [(r["text"], r["verified"]) for r in check_ids(answer, SHOWN_113)] == [("PO 114", False)]
    assert unverified_values(answer, SHOWN_113) == ["PO 114"]


def test_correct_record_ids_and_amounts_pass():
    for answer in ["PO 113 (BDT 12.4 lakh) was approved by a Manager.", "Order #113 broke the rule.",
                   "Purchase order 113, worth BDT 12,40,000, needed a Director."]:
        assert unverified_values(answer, SHOWN_113) == [], answer
    # 6,85,000 is an amount (not in the results): a number to flag, never an id.
    assert unverified_values("PO 113 is BDT 6,85,000.", SHOWN_113) == ["6,85,000"]


def test_ids_must_belong_to_the_table_the_reference_names():
    shown = {"r1": {"sql": "SELECT id, name FROM divisions", "rows": [{"id": 4, "name": "Textiles"}]},
             "r2": {"sql": "SELECT division_id, SUM(amount_bdt) AS total FROM purchase_orders GROUP BY division_id",
                    "rows": [{"division_id": 2, "total": 5.0}]}}
    assert [r["verified"] for r in check_ids("PO 4 and PO 2", shown)] == [False, False]   # not PO ids
    assert [r["verified"] for r in check_ids("ID 4 and ID 2", shown)] == [True, True]     # any table


def test_ids_named_in_the_request_or_earlier_context_count():
    given = {"request": ["Is PO 114 compliant?"], "context": "Step 1 found that PO 61 broke rule 4.1."}
    assert unverified_values("PO 114 and PO 61 are fine.", given) == []
    assert unverified_values("PO 62 is fine.", given) == ["62"]     # flagged once (as a number)


def test_final_answer_check_flags_wrong_record_ids():
    step = {"index": 1, "question": "Which POs broke the approval rule?", "hits": [],
            "tool_results": {f"s1.{k}": v for k, v in SHOWN_113.items()}}
    assert check_text("PO 114 was approved by a Manager.", [step], "Which POs broke it?") == (["PO 114"], [])
    assert check_text("PO 113 was approved by a Manager.", [step], "Which POs broke it?") == ([], [])


# ----------------------------------------------------------------------------- rule coverage

from app.guardrails import missing_sections, mentioned_sections, not_checked_lines, section_list   # noqa: E402

RULES = [{"doc_name": "Procurement Policy", "section": "3.1", "title": "Approval limits"},
         {"doc_name": "Procurement Policy", "section": "4.1", "title": "Three-quotation rule"}]


def test_sections_named_in_an_answer_count_as_covered():
    assert [m["section"] for m in mentioned_sections(
        "PO 61 broke Section 3.1; §4.1 and rule 3.4 too (Procurement Policy, Sections 5.1 and 5.2).")] == \
        ["3.1", "4.1", "5.1", "5.2", "3.4"]
    assert missing_sections("PO 61 broke Section 3.1. Not checked: Section 4.1 - no calls left.", RULES) == []
    assert missing_sections("PO 61 broke rule 3.1a.", RULES) == [RULES[1]]           # a part covers 3.1
    assert missing_sections("PO 61 broke Section 3.", RULES) == RULES                # "Section 3" is too vague
    assert missing_sections("PO 61 broke Leave Policy, Section 4.1.", RULES[1:]) == RULES[1:]   # other document


def test_skipped_sections_are_named_for_the_repair_and_the_automatic_lines():
    assert section_list(RULES[1:]) == "Section 4.1" and section_list(RULES) == "Sections 3.1 and 4.1"
    assert not_checked_lines(RULES[1:]) == ["Not checked: Section 4.1 - not verified"]


def test_section_labels_are_not_numbers_to_check():
    assert extract_numbers("§4.1, rule 3.4 and Section 5.2 apply") == []


# ----------------------------------------------------------------------------- id-amount pairing

from app.guardrails import wrong_pairs   # noqa: E402

THREE_POS = {"r1": {"sql": "SELECT id, amount_bdt, quotations_received FROM purchase_orders WHERE x",
                    "rows": [{"id": 61, "amount_bdt": 685000.0, "quotations_received": 3},
                             {"id": 113, "amount_bdt": 1240000.0, "quotations_received": 2},
                             {"id": 169, "amount_bdt": 795500.0, "quotations_received": 3}]},
             "context": "Above BDT 5,00,000 a Director must approve (Procurement Policy, Section 3.1)."}


def test_amounts_written_next_to_the_wrong_record_are_flagged():
    """X02: every number is somewhere in the results, every id was shown, but two are swapped."""
    answer = "PO 61 (6,85,000 BDT), PO 113 (7,95,500 BDT), and PO 169 (12,40,000 BDT) needed a Director."
    assert all(n["verified"] for n in check_numbers(answer, THREE_POS))
    assert wrong_pairs(answer, THREE_POS) == ["7,95,500 next to PO 113", "12,40,000 next to PO 169"]
    assert unverified_values(answer, THREE_POS) == ["7,95,500 next to PO 113", "12,40,000 next to PO 169"]
    assert wrong_pairs("PO 113 had 3 quotations.", THREE_POS) == ["3 next to PO 113"]   # any column


@pytest.mark.parametrize("answer", [
    "PO 61 (6,85,000 BDT), PO 113 (12.4 lakh) and PO 169 (7.95 lakh) needed a Director.",
    "PO 113 was above the 5,00,000 BDT limit (Section 3.1).",                  # a threshold from the context
    "POs 61, 113 and 169 were 6.85 lakh, 12.4 lakh and 7.95 lakh.",            # a list owns its values
    "PO 113 broke the rule. PO 169: 7,95,500 BDT.",                            # sentences are separate
    "PO 7 (7,95,500 BDT)",                                                     # PO 7 was never shown
])
def test_right_amounts_thresholds_and_lists_pass(answer):
    assert wrong_pairs(answer, THREE_POS) == []


def test_final_answer_check_flags_wrong_pairs():
    step = {"index": 1, "question": "Which POs broke it?", "hits": [],
            "tool_results": {"s1.r1": THREE_POS["r1"]}}
    numbers, _ = check_text("PO 113 (7,95,500 BDT) broke it.", [step], "Which POs broke it?")
    assert numbers == ["7,95,500 next to PO 113"]


def test_citations_with_special_spaces_are_found():
    for space in (" ", " ", " "):
        [c] = extract_citations(f"(Procurement{space}Policy, Section{space}3.1)")
        assert (c["doc_name"], c["section"]) == ("Procurement Policy", "3.1")
    hits = [{"doc_name": "Procurement Policy", "section": "3.1"}]
    assert check_citations("(Procurement Policy, Section 3.1)", hits)[0]["verified"] is True


@pytest.mark.parametrize("text", ["(Procurement Policy, Section 3.1 / 3.3)", "(Procurement Policy, Section 3.1/3.3)",
                                  "§ 3.1 / § 3.3"])
def test_a_slash_separates_cited_sections(text):
    assert [c["section"] for c in extract_citations(text)] == ["3.1", "3.3"]
    rules = [{"doc_name": "Procurement Policy", "section": s} for s in ("3.1", "3.3")]
    assert missing_sections(text, rules) == []          # X01's final answer: 3.3 is covered

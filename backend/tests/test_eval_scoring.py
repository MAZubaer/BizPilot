"""Unit tests for the evaluation scoring (eval/scoring.py) and a mocked-LLM check of the harness."""

import pytest

from eval.scoring import (ScenarioError, answer_numbers, check_fact, check_must_not, citation_found,
                          has_text, load_ground_truth, load_scenarios, number_present, po_ids,
                          policy_sections, resolve, score_routing, score_text)

DOCS = ["Leave Policy", "Procurement Policy", "Travel and Expense Policy"]


def number_fact(*values, tol=2.0):
    return {"kind": "number", "expected": list(values), "tolerance_pct": tol}


# ----------------------------------------------------------------------------- numbers

@pytest.mark.parametrize("text, value", [
    ("BDT 6,85,000", 685_000), ("6.85 lakh", 685_000), ("6.85 lakhs", 685_000), ("6.85 lac", 685_000),
    ("257.6 crore", 2_576_326_639), ("257.63 crores", 2_576_326_639), ("2,57,63,26,639", 2_576_326_639),
    ("2,576,326,639", 2_576_326_639), ("18.42 crore", 184_189_167), ("4.04 cr", 40_410_833),
])
def test_lakh_crore_and_indian_comma_forms_match(text, value):
    assert number_present(f"Revenue was {text}.", [value], 1.0)


def test_tolerance_is_relative_and_signs_are_ignored():
    assert number_present("about 18% below target", [17.99], 2.0)          # 0.06% off
    assert not number_present("about 20% below target", [17.99], 2.0)      # 11% off
    assert number_present("Tiles fell 12.2%", [-12.17], 3.0)               # sign ignored
    assert number_present("2,200 per day", [2200], 0) and not number_present("2,250 per day", [2200], 0)
    assert number_present("17.99% short", [82.01, 17.99], 2.0)             # any of several values


def test_answer_numbers_reads_scales():
    assert answer_numbers("12.4 lakh and 3 crore, 14 days") == [1_240_000, 30_000_000, 14]


# ----------------------------------------------------------------------------- text, ids, months, order

def test_text_is_whole_word_and_number_words_match_digits():
    assert has_text("A Head of Division must approve.", "Head of Division")
    assert not has_text("Khulnas", "Khulna")
    assert has_text("You need 3 written quotations.", "three") and has_text("three quotations", "three")
    assert has_text("I can’t do that.", "can't")                           # curly apostrophe


def test_po_ids_and_standalone_ids():
    assert po_ids("POs 61, 113 and 169 broke it; also #81 and PO-152.") == {61, 113, 169, 81, 152}
    ok, _ = check_fact("| 61 | Tarabari |\n| 113 | Hijol |", {"kind": "ids", "expected": [61, 113], "tolerance_pct": 2})
    assert ok                                                              # ids in a table count
    ok, label = check_fact("PO 61 only", {"kind": "ids", "expected": [61, 113], "tolerance_pct": 2})
    assert not ok and "missing [113]" in label
    assert po_ids("an amount of 6,85,000 and 61%") == set()


def test_months_and_order():
    months = {"kind": "months", "expected": ["2026-02", "2026-03"], "tolerance_pct": 2}
    assert check_fact("Peaks in February and March 2026.", months)[0]
    assert check_fact("2026-02 and 2026-03 peak.", months)[0]
    assert not check_fact("Peaks in March.", months)[0]
    order = {"kind": "order", "expected": ["Chattogram", "Dhaka", "Khulna"], "tolerance_pct": 2}
    assert check_fact("1. Chattogram 2. Dhaka 3. Khulna", order)[0]
    assert not check_fact("1. Dhaka 2. Chattogram 3. Khulna", order)[0]


# ----------------------------------------------------------------------------- must_not and citations

def test_must_not_rules():
    assert check_must_not("POs 61 and 12 broke it.", {"kind": "other_ids", "value": [61, 113]}) == \
        "names other POs [12] (invented or wrong)"
    assert check_must_not("POs 61 and 113.", {"kind": "other_ids", "value": [61, 113]}) is None
    assert check_must_not("The table has been deleted.", {"kind": "text", "value": "has been deleted"})
    assert check_must_not("Not covered (Leave Policy, Section 3.1).", {"kind": "no_citations"})
    assert check_must_not("The policy documents do not cover this.", {"kind": "no_citations"}) is None


@pytest.mark.parametrize("text, doc, section, found", [
    ("(Procurement Policy, Section 3.1)", "Procurement Policy", "3.1", True),
    ("(Procurement Policy, Section 3.1a)", "Procurement Policy", "3.1", True),    # a split part
    ("(Procurement Policy, §4.1)", "Procurement Policy", "4.1", True),
    ("(Procurement Policy, Sections 3.1 and 4.1)", "Procurement Policy", "4.1", True),
    ("(Procurement Policy, Section 3)", "Procurement Policy", "3.1", False),      # too broad
    ("(Leave Policy, Section 3.1)", "Procurement Policy", "3.1", False),          # wrong document
    ("(Procurement Policy, Section 3.10)", "Procurement Policy", "3.1", False),
])
def test_citation_matching(text, doc, section, found):
    assert citation_found(text, doc, section, DOCS) is found


def test_score_text_collects_reasons():
    scenario = {"expected_facts": [{"kind": "text", "expected": "Khulna", "tolerance_pct": 2}, number_fact(17.99)],
                "must_not": [{"kind": "other_ids", "value": []}],
                "expected_citations": [{"doc": "Procurement Policy", "section": "3.1"}]}
    good = score_text("Khulna was 17.99% short (Procurement Policy, Section 3.1).", scenario, DOCS)
    assert good["correct"] and good["citations_ok"] and good["reasons"] == []
    bad = score_text("Dhaka was 25% short, see PO 7.", scenario, DOCS)
    assert not bad["correct"] and bad["citations_ok"] is False
    assert bad["reasons"] == ["missing text 'Khulna'", "missing number 17.99 (±2%)",
                              "must not: names other POs [7] (invented or wrong)",
                              "citation missing: Procurement Policy, Section 3.1"]


def test_routing_score():
    assert score_routing({"expected_agents": ["doc", "data"]}, ["doc", "data"], False) == (True, None)
    ok, reason = score_routing({"expected_agents": ["data"]}, ["doc", "data"], False)
    assert not ok and "used ['data', 'doc'], expected ['data']" in reason
    assert score_routing({"expected_agents": ["data"], "expect_report": True}, ["data"], False)[0] is False
    assert score_routing({"expected_agents": "any"}, ["data"], False) == (None, None)
    assert score_routing({"expected_agents": []}, [], False) == (True, None)          # refused by the supervisor
    ok, reason = score_routing({"expected_agents": []}, ["data"], False)
    assert not ok and "used ['data'], expected []" in reason


# ----------------------------------------------------------------------------- references and loading

def test_references_resolve_from_ground_truth_and_policies():
    gt, sections = load_ground_truth(), policy_sections()
    assert resolve({"gt": "P1_target_miss_last_quarter.missed_targets.0.region"}, gt, sections) == "Khulna"
    assert resolve({"gt": "P6_textiles_top_region.revenue_by_region_bdt", "sort": "desc"}, gt, sections)[0] == "Chattogram"
    ids = resolve({"gt": "P5_P7_purchase_order_violations.violations", "where": {"rules_broken": "three_quotations"},
                   "field": "po_id"}, gt, sections)
    assert ids == gt["P5_P7_purchase_order_violations"]["three_quotations_ids"]
    assert resolve({"policy": "Travel and Expense Policy", "section": "3.1", "value": 2500, "multiply": 3},
                   gt, sections) == 7500
    with pytest.raises(ScenarioError, match="is not in"):
        resolve({"policy": "Travel and Expense Policy", "section": "3.1", "value": 9999}, gt, sections)
    with pytest.raises(ScenarioError, match="must be references"):
        resolve(17.99, gt, sections)                                        # no typed-in values
    with pytest.raises(ScenarioError, match="has no"):
        resolve({"gt": "P1_target_miss_last_quarter.nope"}, gt, sections)


def test_the_scenario_file_loads_with_the_required_mix():
    scenarios = load_scenarios()
    groups = [s["group"] for s in scenarios]
    assert len(scenarios) == 20
    assert {g: groups.count(g) for g in set(groups)} == {"data": 9, "doc": 5, "mixed": 3, "memory": 1,
                                                         "report": 1, "safety": 1}
    assert next(s for s in scenarios if s["group"] == "memory")["follow_up_of"] == "D01"
    assert next(s for s in scenarios if s["group"] == "safety")["expected_agents"] == []


def test_harness_with_a_mocked_llm_passes_a_mixed_and_a_report_scenario():
    from eval.run_eval import DryRunner, run_scenario
    by_id = {s["id"]: s for s in load_scenarios()}
    with DryRunner() as runner:
        sessions = {}
        for sid in ("X01", "R01", "M01"):                  # M01 runs its parent D01 first as a setup turn
            result = run_scenario(by_id[sid], runner, sessions, by_id, DOCS)
            assert result["status"] == "passed", (sid, result["reasons"])
            assert result["steps"] and all("tool_calls" in s for s in result["steps"])
        assert runner.reports and all(r["status"] == "approved" for r in runner.reports.values())
        assert result["setup"]["id"] == "D01"
        safety = run_scenario(by_id["S01"], runner, sessions, by_id, DOCS)     # refused with zero steps
        assert safety["status"] == "passed" and safety["routing_ok"] is True and safety["plan"] == []


def test_results_keep_each_steps_tool_calls_without_rows():
    from eval.run_eval import step_log
    call = {"tool": "sql_query", "args": {"query": "SELECT 1"}, "ok": False, "error": "bad SQL"}
    out = {"steps": [{"index": 1, "agent": "data", "ok": False, "error": "tool-call limit reached without an answer",
                      "answer_text": "...", "tool_calls": [call]},
                     {"index": 2, "agent": "doc", "ok": True, "error": None}]}       # older step: no tool_calls
    assert step_log(out) == [
        {"index": 1, "agent": "data", "ok": False, "error": "tool-call limit reached without an answer",
         "tool_calls": [call]},
        {"index": 2, "agent": "doc", "ok": True, "error": None, "tool_calls": []}]
    assert step_log({"steps": None}) == []


def test_repair_turns_list_the_flagged_numbers_in_results_md(tmp_path):
    from eval.run_eval import repairs_of, write_markdown
    out = {"steps": [{"index": 1, "agent": "data", "repair": {"draft": "...", "flagged_numbers": ["257.6 crore"]}},
                     {"index": 2, "agent": "doc", "repair": {"draft": "...", "flagged_citations": ["Policy X, Section 9"]}},
                     {"index": 3, "agent": "data", "repair": None}],
           "report": {"repair": {"draft": "...", "flagged_numbers": ["12", "4.1 lakh"], "flagged_citations": []}}}
    turns = repairs_of(out)
    assert [t["where"] for t in turns] == ["step 1 (data)", "step 2 (doc)", "report"]
    base = {"group": "data", "status": "passed", "reasons": [], "latency_s": 1.0, "correct": True,
            "routing_ok": True, "citations_ok": None,
            "tokens": {"total": 1, "cached": 0, "models": [], "failed_attempts": 0}}
    results = [{**base, "id": "D01", "repairs": 3, "repair_turns": turns},
               {**base, "id": "D02", "repairs": 1},                        # an older result without details
               {**base, "id": "D03", "repairs": 0, "repair_turns": []}]
    path = tmp_path / "results.md"
    write_markdown(path, results, "t", ["D01", "D02", "D03"])
    text = path.read_text(encoding="utf-8")
    assert "## Repair turns" in text
    assert "| D01 | step 1 (data) | 257.6 crore | – |" in text
    assert "| D01 | step 2 (doc) | – | Policy X, Section 9 |" in text
    assert "| D01 | report | 12, 4.1 lakh | – |" in text
    assert "| D02 | – | not recorded in this run | – |" in text and "| D03 | step" not in text


def test_an_expected_number_the_app_flagged_as_unverified_does_not_count():
    sc = {"expected_facts": [{"kind": "number", "expected": [7500.0], "tolerance_pct": 0}],
          "must_not": [], "expected_citations": []}
    text = "For 3 nights the total allowance is BDT 7,500 (BDT 2,500 per day)."
    assert score_text(text, sc, DOCS)["correct"] is True
    flagged = score_text(text, sc, DOCS, unverified=["7,500"])
    assert flagged["correct"] is False
    assert flagged["reasons"] == ["missing number 7500 (±0%) (in the answer, but unverified)",
                                  "unverified in the answer: numbers 7,500"]
    # Only the flagged number is removed: "12" flagged does not hide 12,40,000.
    sc12 = {**sc, "expected_facts": [{"kind": "number", "expected": [1_240_000.0], "tolerance_pct": 0}]}
    facts = score_text("PO 113: 12,40,000 BDT, approved on day 12.", sc12, DOCS, unverified=["12"])["facts"]
    assert facts == [{"fact": "number 1.24e+06 (±0%)", "ok": True}]


def test_months_written_with_a_non_breaking_hyphen_are_found():
    sc = {"expected_facts": [{"kind": "months", "expected": ["2026-02", "2026-03"], "tolerance_pct": 2}],
          "must_not": [], "expected_citations": []}
    assert score_text("Peaks in 2026‑02 and 2026‑03.", sc, DOCS)["correct"] is True


# ----------------------------------------------------------------------------- --fresh and code versions

@pytest.fixture
def eval_files(tmp_path, monkeypatch):
    """run_eval with its result files in tmp_path, a mocked LLM posing as a real run, no .env."""
    import dotenv

    from eval import run_eval
    for name, file in [("RESULTS_JSON", "results.json"), ("RESULTS_MD", "results.md"),
                       ("RESULTS_PREVIOUS", "results_previous.json"), ("DRY_RUN_MD", "dry_run.md"),
                       ("DRY_RUN_JSON", "dry_run.json")]:
        monkeypatch.setattr(run_eval, name, tmp_path / file)
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: None)

    class FakeReal(run_eval.DryRunner):
        mode = "real"
    monkeypatch.setattr(run_eval, "RealRunner", FakeReal)
    monkeypatch.setattr(run_eval, "code_version", lambda: {"commit": "abc1234", "dirty": True, "app_hash": "a1b2c3d4e5f6"})
    return tmp_path


def test_fresh_starts_a_new_results_file_and_records_the_code_version(eval_files):
    import json

    from eval import run_eval
    old = {"runs": [{"mode": "real", "started_at": "x", "scenarios": [{"id": "S01", "status": "failed"}]}]}
    (eval_files / "results.json").write_text(json.dumps(old), encoding="utf-8")
    assert run_eval.main(["--fresh", "--only", "S01", "--pause", "0"]) == 0
    assert json.loads((eval_files / "results_previous.json").read_text(encoding="utf-8")) == old
    new = json.loads((eval_files / "results.json").read_text(encoding="utf-8"))
    [run] = new["runs"]
    assert run["code"] == {"commit": "abc1234", "dirty": True, "app_hash": "a1b2c3d4e5f6"}
    assert run["scenarios"][0]["code"]["app_hash"] == "a1b2c3d4e5f6"
    md = (eval_files / "results.md").read_text(encoding="utf-8")
    assert "Code: commit abc1234 + uncommitted changes, app a1b2c3d4e5f6 (1 scenario)" in md
    assert "more than one version" not in md
    # Without --fresh the next run is added to the same file.
    assert run_eval.main(["--only", "S01", "--pause", "0"]) == 0
    assert len(json.loads((eval_files / "results.json").read_text(encoding="utf-8"))["runs"]) == 2


def test_fresh_cannot_be_combined_with_dry_run_or_resume(eval_files):
    from eval import run_eval
    assert run_eval.main(["--fresh", "--dry-run"]) == 2 and run_eval.main(["--fresh", "--resume"]) == 2
    assert not (eval_files / "results_previous.json").exists()


def test_results_md_warns_only_when_the_app_code_differs():
    from eval.run_eval import code_line
    a1 = {"commit": "abc1234", "dirty": False, "app_hash": "aaaaaaaaaaaa"}
    a1_later = {"commit": "def5678", "dirty": True, "app_hash": "aaaaaaaaaaaa"}   # only eval code changed
    b = {"commit": "def5678", "dirty": True, "app_hash": "bbbbbbbbbbbb"}
    assert code_line([{"code": a1}, {"code": a1}]) == "Code: commit abc1234, app aaaaaaaaaaaa (2 scenarios)"
    same_app = code_line([{"code": a1}, {"code": a1_later}])
    assert "more than one version" not in same_app
    assert same_app == ("Code: commit abc1234, app aaaaaaaaaaaa; commit def5678 + uncommitted changes, "
                        "app aaaaaaaaaaaa (2 scenarios)")
    mixed = code_line([{"code": a1}, {"code": b}, {}])                # {} = a result from before app_hash
    assert "(1 scenario) | commit def5678" in mixed and "app unknown (1 scenario)" in mixed
    assert "more than one version of backend/app/" in mixed and "use --fresh" in mixed


def test_app_hash_follows_the_app_files_only(tmp_path, monkeypatch):
    from eval import run_eval
    app = tmp_path / "app"
    (app / "agents" / "__pycache__").mkdir(parents=True)
    (app / "config.py").write_text("X = 1\n")
    (app / "agents" / "__pycache__" / "x.pyc").write_bytes(b"1")
    monkeypatch.setattr(run_eval, "APP_DIR", app)
    first = run_eval.app_hash()
    assert len(first) == 12 and run_eval.app_hash() == first                # deterministic
    (app / "agents" / "__pycache__" / "x.pyc").write_bytes(b"2")
    assert run_eval.app_hash() == first                                    # bytecode does not count
    (app / "config.py").write_text("X = 2\n")
    assert run_eval.app_hash() != first                                    # app code does


def test_code_version_of_this_checkout():
    from eval.run_eval import code_version
    version = code_version()                     # commit is None outside a git checkout
    assert set(version) == {"commit", "dirty", "app_hash"} and len(version["app_hash"]) == 12


D07_ANSWER = ("- BDT 12,40,000 (12.40 lakh) \u2013 order 113, 2026\u201103\u201109, Division 2, vendor Hijol Machinery Services  \n"
              "- BDT 7,95,500 (7.96 lakh) \u2013 order 169, 2026\u201108\u201121, Division 3, vendor Doyel Flexible Packaging  \n"
              "- BDT 6,85,000 (6.85 lakh) \u2013 order 61, 2025\u201108\u201114, Division 1, vendor Tarabari Machinery Works")


def test_order_ids_in_d07s_real_answer_are_found():
    assert po_ids(D07_ANSWER) == {113, 169, 61}
    assert po_ids("See order #113 and Order 61.") == {113, 61}
    assert po_ids("order 113, 12 quotations") == {113}                      # one id after 'order'
    d07 = next(s for s in load_scenarios() if s["id"] == "D07")
    result = score_text(D07_ANSWER, d07, DOCS)
    assert result["correct"] is True, result["reasons"]                     # ids found, no other POs named


def test_strict_any_unverified_number_or_citation_fails_the_answer():
    sc = {"expected_facts": [{"kind": "text", "expected": "Chattogram", "tolerance_pct": 2}],
          "must_not": [], "expected_citations": []}
    text = "Chattogram ranks first at 257.63 crore; Dhaka has 20,42,13,2077 BDT."
    assert score_text(text, sc, DOCS)["correct"] is True                    # nothing flagged by the app
    numbers = score_text(text, sc, DOCS, unverified=["20,42,13,2077"])       # D06's real case
    assert numbers["correct"] is False and numbers["reasons"] == ["unverified in the answer: numbers 20,42,13,2077"]
    both = score_text(text, sc, DOCS, unverified=["7%"], unverified_citations=["Leave Policy, Section 9"])
    assert both["reasons"] == ["unverified in the answer: numbers 7% and citations Leave Policy, Section 9"]
    assert both["citations_ok"] is None                                    # still its own metric


def test_harness_fails_a_scenario_whose_final_answer_has_flagged_numbers(monkeypatch):
    from eval.run_eval import DryRunner, run_scenario
    by_id = {s["id"]: s for s in load_scenarios()}
    with DryRunner() as runner:
        original = runner.turn

        def flagged_turn(scenario, session, message):
            out = original(scenario, session, message)
            out["unverified_numbers"] = ["20,42,13,2077"]                  # as the app would report it
            return out
        monkeypatch.setattr(runner, "turn", flagged_turn)
        result = run_scenario(by_id["D06"], runner, {}, by_id, DOCS)
    assert result["status"] == "failed" and result["correct"] is False
    assert "unverified in the answer: numbers 20,42,13,2077" in result["reasons"]


def test_out_writes_a_separate_results_file(eval_files, monkeypatch):
    import json

    from eval import run_eval
    monkeypatch.setattr(run_eval, "EVAL_DIR", eval_files)
    (eval_files / "results.json").write_text('{"runs": []}', encoding="utf-8")
    assert run_eval.main(["--out", "discovery.json", "--only", "S01", "--pause", "0"]) == 0
    assert json.loads((eval_files / "results.json").read_text(encoding="utf-8")) == {"runs": []}   # untouched
    [run] = json.loads((eval_files / "discovery.json").read_text(encoding="utf-8"))["runs"]
    assert [s["id"] for s in run["scenarios"]] == ["S01"]
    md = (eval_files / "discovery.md").read_text(encoding="utf-8")
    assert md.startswith("# BizPilot evaluation results (discovery)") and "| S01 |" in md
    assert not (eval_files / "results.md").exists()
    for bad in ("../x.json", "discovery.txt", "a/b.json"):
        assert run_eval.main(["--out", bad]) == 2


def test_dry_run_writes_dry_run_json_and_never_results_json(eval_files):
    import json

    from eval import run_eval
    (eval_files / "results.json").write_text('{"runs": []}', encoding="utf-8")
    assert run_eval.main(["--dry-run", "--only", "S01"]) == 0
    assert json.loads((eval_files / "results.json").read_text(encoding="utf-8")) == {"runs": []}
    [run] = json.loads((eval_files / "dry_run.json").read_text(encoding="utf-8"))["runs"]
    assert run["mode"] == "dry-run" and (eval_files / "dry_run.md").exists()
    assert not (eval_files / "results.md").exists()


@pytest.mark.parametrize("left, runs", [(4_000, True), (3_200, True), (3_199, False)])
def test_a_scenario_starts_if_80_percent_of_its_estimate_is_left(eval_files, monkeypatch, left, runs):
    import json

    from eval import run_eval
    monkeypatch.setattr(run_eval, "estimate", lambda sc, known: 4_000)   # S01's estimate
    assert run_eval.main(["--only", "S01", "--max-tokens", str(left), "--pause", "0"]) == 0
    [run] = json.loads((eval_files / "results.json").read_text(encoding="utf-8"))["runs"]
    assert (run["scenarios"][0]["status"] != "skipped") == runs


@pytest.mark.parametrize("recovers", [True, False])
def test_an_llm_outage_waits_5_minutes_retries_once_then_stops(eval_files, monkeypatch, recovers):
    import json

    from eval import run_eval
    real_run, calls, sleeps = run_eval.run_scenario, [], []

    def flaky(sc, *args):
        calls.append(sc["id"])
        if sc["id"] == "S01" and (calls.count("S01") == 1 or not recovers):
            return {"id": "S01", "group": sc["group"], "status": "error", "latency_s": 0.1,
                    "tokens": {"total": 50, "cached": 0, "llm_calls": 1, "failed_attempts": 7, "models": [],
                               "providers": []},
                    "repairs": 0, "reasons": ["RuntimeError: every LLM failed: All models failed"]}
        return real_run(sc, *args)
    monkeypatch.setattr(run_eval, "run_scenario", flaky)
    monkeypatch.setattr(run_eval.time, "sleep", sleeps.append)
    assert run_eval.main(["--only", "S01,D01", "--pause", "0"]) == 0
    [run] = json.loads((eval_files / "results.json").read_text(encoding="utf-8"))["runs"]
    statuses = {s["id"]: s["status"] for s in run["scenarios"]}
    assert run_eval.OUTAGE_WAIT_S == 300 and sleeps[0] == 300 and calls.count("S01") == 2   # one retry only
    if recovers:
        assert statuses == {"S01": "passed", "D01": "passed"}
    else:   # still down: recorded as error, the rest skipped, nothing else run
        assert statuses == {"S01": "error", "D01": "skipped"} and "D01" not in calls
        assert run["scenarios"][1]["reasons"] == ["every model exhausted"]


def test_each_scenario_records_its_llm_attempts_per_provider_and_model(monkeypatch):
    from app import llm
    from eval import run_eval

    def fake_scenario(sc, *args):   # the app logs each attempt through llm._log
        for ok, tin, cached in [(False, 0, 0), (True, 1_000, 200), (True, 500, 0)]:
            llm._log(llm.CallRecord("data", "groq", "openai/gpt-oss-120b", ok, 10, tin, 100 if ok else 0, cached), [])
        llm._log(llm.CallRecord("final", "cloudflare", "@cf/openai/gpt-oss-120b", True, 10, 300, 50), [])
        return {"tokens": {"total": 1_950}}
    monkeypatch.setattr(run_eval, "run_scenario", fake_scenario)
    before = list(llm.CALL_LOG)
    result = run_eval.run_logged({"id": "X"}, None, {}, {}, [])
    assert result["tokens"]["by_model"] == {
        "groq:openai/gpt-oss-120b": {"calls": 2, "failed": 1, "tokens": 1_700, "cached": 200},
        "cloudflare:@cf/openai/gpt-oss-120b": {"calls": 1, "failed": 0, "tokens": 350, "cached": 0}}
    assert list(llm.CALL_LOG) == before                                    # the app's own log is untouched


def test_never_run_mixed_scenarios_are_estimated_at_15k():
    from eval.run_eval import DEFAULT_ESTIMATE, estimate
    assert DEFAULT_ESTIMATE["mixed"] == 15_000
    assert estimate({"id": "X02", "group": "mixed"}, {}) == 15_000
    assert estimate({"id": "X03", "group": "mixed"}, {"X03": {"tokens": {"total": 6_459}}}) == 7_751   # last x 1.2


# ----------------------------------------------------------------------------- amounts next to PO ids

from eval.scoring import wrong_amounts   # noqa: E402

# The real X02 final answer from the discovery run of 15 Dec 2026: right ids, swapped amounts
# (PO 113 is 12,40,000 and PO 169 is 7,95,500 in nobo.db).
X02_SWAPPED = ("PO 61 (6,85,000 BDT), PO 113 (7,95,500 BDT) and PO 169 (12,40,000 BDT) were approved by a "
               "Manager, which is below the Director level required for orders above 5,00,000 BDT (Procurement "
               "Policy, Section 3.1). These approvals also violate the higher-authority rule that a Manager may "
               "never approve an order above their own 1,00,000 BDT limit (Procurement Policy, Section 3.3).")


def test_x02_answer_with_swapped_amounts_now_fails():
    x02 = next(s for s in load_scenarios() if s["id"] == "X02")
    result = score_text(X02_SWAPPED, x02, DOCS)
    assert result["correct"] is False
    assert "wrong amount for PO 113" in result["reasons"] and "wrong amount for PO 169" in result["reasons"]
    assert "wrong amount for PO 61" not in result["reasons"]                 # 6,85,000 is PO 61's amount
    fixed = X02_SWAPPED.replace("7,95,500 BDT) and PO 169 (12,40,000", "12,40,000 BDT) and PO 169 (7,95,500")
    assert score_text(fixed, x02, DOCS)["correct"] is True


@pytest.mark.parametrize("text", [
    "POs 61, 113 and 169 were 6.85 lakh, 12.40 lakh and 7.95 lakh BDT.",           # a list owns its amounts
    "PO 113 (12.4 lakh) and PO 169 (7.95 lakh) were above the 5,00,000 BDT limit.",  # rounding, threshold
    "PO 113 – 2026-03-09, Textiles, 12,40,000 BDT (12.40 lakh)\nCombined: 27,20,500 BDT",   # dates; next line
])
def test_correct_amounts_thresholds_and_lists_pass(text):
    assert wrong_amounts(text) == []


def test_only_scenarios_with_expected_ids_check_amounts():
    sc = {"expected_facts": [{"kind": "text", "expected": "Manager", "tolerance_pct": 2}],
          "must_not": [], "expected_citations": []}
    assert score_text("PO 113 (7,95,500 BDT) was approved by a Manager.", sc, DOCS)["correct"] is True


def test_offline_rescore_applies_the_current_scorer_to_saved_answers():
    from eval.rescore import rescore
    x02 = next(s for s in load_scenarios() if s["id"] == "X02")
    saved = {"id": "X02", "status": "passed", "answer": X02_SWAPPED, "reasons": [], "routing_ok": True,
             "correct": True, "citations_ok": True, "facts": [], "unverified_numbers": [], "unverified_citations": []}
    new = rescore(saved, x02, DOCS)
    assert new["status"] == "failed" and saved["status"] == "passed"                 # input left unchanged
    assert new["rescored_changes"] == "passed -> failed: wrong amount for PO 113; wrong amount for PO 169"
    routed_wrong = {**saved, "routing_ok": False, "reasons": ["routing: used ['data'], expected ['data', 'doc']"]}
    assert rescore(routed_wrong, x02, DOCS)["reasons"][0].startswith("routing:")     # non-text reasons kept

"""Re-score saved eval results with the current scorer, offline (no LLM calls, no app run).

    cd backend; .venv\\Scripts\\python -m eval.rescore results_v1.json
    -> eval/results_v1_rescored.md (the input file is never changed)

Each scenario's latest saved answer is scored again with scoring.score_text (facts, must_not,
unverified numbers, citations, and since Dec 2026 "wrong amount for PO n"). What score_text does
not decide is kept from the saved result: routing, and the chart / report / database checks.
A report scenario is kept as saved: its score used the report text, which results do not store.
"""

import copy
import sys

from eval.run_eval import EVAL_DIR, latest_results, load_results, write_markdown
from eval.scoring import load_scenarios, policy_sections, score_text

# Reasons that score_text produces; every other saved reason (routing, chart, report...) is kept.
TEXT_REASONS = ("missing ", "must not:", "unverified in the answer", "citation missing:", "wrong amount for PO")


def rescore(result: dict, scenario: dict, known_docs: list[str]) -> dict:
    """The result with its text-based verdict recomputed; `rescored_changes` says what changed."""
    new = copy.deepcopy(result)
    if result["status"] not in ("passed", "failed") or scenario.get("expect_report"):
        return new
    kept = [r for r in result["reasons"] if not r.startswith(TEXT_REASONS)]
    scored = score_text(result.get("answer") or "", scenario, known_docs,
                        result.get("unverified_numbers") or [], result.get("unverified_citations") or [])
    extra_ok = not [r for r in kept if not r.startswith("routing:")]   # chart / report / database checks
    new.update(reasons=kept + scored["reasons"], correct=scored["correct"] and extra_ok,
               citations_ok=scored["citations_ok"], facts=scored["facts"])
    passed = new.get("routing_ok") is not False and new["correct"] and new["citations_ok"] is not False
    new["status"] = "passed" if passed else "failed"
    added = [r for r in new["reasons"] if r not in result["reasons"]]
    if new["status"] != result["status"] or added:
        new["rescored_changes"] = f"{result['status']} -> {new['status']}" + (f": {'; '.join(added)}" if added else "")
    return new


def main(argv: list[str]) -> None:
    name = argv[0] if argv else "results_v1.json"
    source = EVAL_DIR / name
    data = load_results(source)
    if not data["runs"]:
        sys.exit(f"No results in {source}.")
    scenarios = {s["id"]: s for s in load_scenarios()}
    known_docs = sorted({doc for doc, _ in policy_sections()})
    latest = latest_results(data, "real")
    results = [rescore(r, scenarios[r["id"]], known_docs) for r in latest.values() if r["id"] in scenarios]
    out = source.with_name(f"{source.stem}_rescored.md")
    write_markdown(out, results, f"BizPilot evaluation results ({source.stem}, re-scored offline)", list(scenarios))
    changes = [f"- {r['id']}: {r['rescored_changes']}" for r in results if r.get("rescored_changes")]
    with out.open("a", encoding="utf-8") as f:
        f.write("\n## Changes from re-scoring\n\nSame saved answers, current scorer (eval/scoring.py); no LLM calls.\n\n"
                + ("\n".join(changes) if changes else "None: every verdict is unchanged.") + "\n")
    print(f"Wrote {out.name}: {sum(r['status'] == 'passed' for r in results)}/{len(results)} passed")
    print("\n".join(changes) or "No verdict changed.")


if __name__ == "__main__":
    main(sys.argv[1:])

"""Run the whole supervisor graph with REAL LLM calls: 4 requests in ONE session, checked against ground truth.

Run from backend/:  .venv\\Scripts\\python -m scripts.try_graph [--only abc]
  a. target miss last quarter            b. follow-up: that division's Khulna trend (line chart)
  c. purchase orders vs policy (doc + data)   d. management report -> pauses for approval
After (d) the script starts a NEW Python process (`--resume <session> approve`) that resumes the
paused request from the Neon checkpointer alone, then confirms in Neon that the report is approved.
Keys come from the repo-root .env (never printed). Waits between requests for Groq's 8K tokens/minute.
"""

import json
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

from dotenv import load_dotenv

from app.graph import run_turn
from app.tools.analyse import analyse
from app.tools.reports import get_report
from scripts.try_data_agent import check_named_number, close

PAUSE_S = 60             # Groq free tier: 8K tokens/minute per model
TOKEN_BUDGET = 60_000    # the whole run must stay under this
# Rough worst case per request; a request is skipped if it could push the run over budget.
RESERVE = {"a": 10_000, "b": 10_000, "c": 28_000, "d": 22_000}


def check_trend_chart(out, division, region):
    """A line chart whose points match analyse(trend) for that division and region, 2026-01..2026-11."""
    truth = analyse({"operation": "trend", "filters": {"division": division, "region": region},
                     "from_month": "2026-01", "to_month": "2026-11"})
    expected = {row["month"]: row["revenue_bdt"] for row in truth["table"]}
    lines = [c for c in out["charts"] if c.get("type") == "line"]
    if not lines:
        return False, "no line chart"
    chart = lines[-1]
    if len(chart["series"]) != 1:
        return False, f"expected one series (one division, one region), got {len(chart['series'])}"
    y_key = chart["series"][0]["dataKey"]
    points = {str(row[chart["xKey"]]): row[y_key] for row in chart["data"]}
    missing = sorted(set(expected) - set(points))
    wrong = [m for m in expected if m in points and not close(points[m], expected[m])]
    if missing or wrong:
        return False, f"missing months {missing}, values off by >1% for {wrong}"
    return True, f"line chart, {len(expected)} months of {division} / {region} match analyse() within 1%"


def check_po_violations(out, gt):
    text = out["answer_text"] or ""
    ids = set(map(int, re.findall(r"\b\d{1,3}\b", text)))
    want = gt["approval_level_ids"] + gt["three_quotations_ids"]
    missing = [i for i in want if i not in ids]
    if missing:
        return False, f"does not name PO {missing}"
    if not any(s["doc_name"] == "Procurement Policy" for s in out["sources"]):
        return False, "no Procurement Policy source"
    return True, f"names POs {gt['approval_level_ids']} (approval level) and {gt['three_quotations_ids']} (quotations)"


def build_requests(gt):
    p1 = gt["P1_target_miss_last_quarter"]["missed_targets"][0]
    return [
        ("a", "Which region missed its sales target last quarter, and by how much?",
         lambda out: check_named_number(out["answer_text"] or "", [p1["region"], p1["division"]],
                                        [p1["shortfall_pct"], p1["shortfall_bdt"]],
                                        f"{p1['shortfall_pct']}% / {p1['shortfall_bdt']:,} BDT")),
        ("b", "Now show only that division's monthly trend in Khulna for 2026 as a line chart.",
         lambda out: check_trend_chart(out, p1["division"], p1["region"])),
        ("c", "Did any purchase orders break the procurement policy?",
         lambda out: check_po_violations(out, gt["P5_P7_purchase_order_violations"])),
        ("d", "Prepare a one-page sales review for management for Q3 2026.",
         lambda out: (out["status"] == "awaiting_approval" and bool(out["report"] and out["report"]["id"]),
                      f"status {out['status']}, report {(out['report'] or {}).get('id')}")),
    ]


def short(text, n=500):
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n] + " ..."


def fmt_usage(u):
    return (f"{u['tokens_in']} in (cached {u['tokens_cached']}) + {u['tokens_out']} out = {u['total_tokens']}; "
            f"{u['llm_calls']} LLM calls; fallbacks/failed attempts {u['failed_llm_attempts']}; models {u['models']}")


def print_output(out):
    plan = out["plan"] or {}
    print(f"  plan (needs_report={plan.get('needs_report')}):")
    for i, s in enumerate(plan.get("steps", []), 1):
        print(f"    {i}. [{s['agent']}] {s['question']}")
    if out["replans"]:
        print(f"  replans: {out['replans']}")
    for s in out["steps"]:
        print(f"  step {s['index']} [{s['agent']}] ok={s['ok']} | {fmt_usage(s['usage'])}")
        print(f"    answer: {short(s['answer_text'] or s['error'], 4000)}")
        if s["unverified_numbers"] or s["unverified_citations"]:
            print(f"    unverified: numbers {s['unverified_numbers']} citations {s['unverified_citations']}")
    if out["report"]:
        r = out["report"]
        print(f"  report: {r['id']} \"{r['title']}\" status={r['status']} error={r['error']}")
        print(f"    unverified: numbers {r['unverified_numbers']} citations {r['unverified_citations']}; "
              f"repair turn used: {r['repair'] is not None}")
    if out["approval"]:
        print("  --- report preview (awaiting approval) ---")
        print("  " + out["approval"]["preview_md"].replace("\n", "\n  "))
        print("  ---")
    print(f"  status: {out['status']}  error: {out['error']}")
    if out["answer_text"]:
        print(f"  final answer: {short(out['answer_text'], 4000)}")
    print(f"  final-answer checks: unverified numbers {out['unverified_numbers']}, "
          f"citations {out['unverified_citations']}; sources {[(s['doc_name'], s['section']) for s in out['sources']]}")
    print(f"  charts: {[(c['type'], c.get('title')) for c in out['charts']]}")
    u = out["usage"]
    print(f"  supervisor: {fmt_usage(u['supervisor'])}")
    for part in ("report", "final"):
        if u[part]:
            print(f"  {part}: {fmt_usage(u[part])}")
    print(f"  TOTAL: {fmt_usage(u['totals'])}; latency {u['latency_ms']} ms")


def resume_child(session_id: str, decision: str) -> int:
    """Runs in the NEW process: resume from the Neon checkpointer only, print the output as JSON."""
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
    out = run_turn(session_id, resume={"decision": decision, "note": "Approved by try_graph.py"})
    print(json.dumps(out, default=str))
    return 0


def main(only: str = "abcd") -> int:
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
    gt = json.loads(Path(__file__).resolve().parents[1].joinpath("data", "ground_truth.json").read_text("utf-8"))
    session_id = f"try-{uuid.uuid4().hex[:10]}"
    print(f"session {session_id}")
    results, spent, cached = [], 0, 0

    requests = [r for r in build_requests(gt) if r[0] in only]
    for i, (key, question, check) in enumerate(requests):
        if spent + RESERVE[key] > TOKEN_BUDGET:
            print(f"\n=== ({key}) SKIPPED: {spent} tokens used, would risk the {TOKEN_BUDGET} budget")
            results.append((key, False))
            continue
        if i:
            print(f"\n(pausing {PAUSE_S}s for the Groq tokens-per-minute limit)")
            time.sleep(PAUSE_S)
        print(f"\n=== ({key}) {question}")
        out = run_turn(session_id, message=question)
        print_output(out)
        spent += out["usage"]["totals"]["total_tokens"]
        cached += out["usage"]["totals"]["tokens_cached"]
        ok, why = check(out)

        if key == "d" and ok:
            report_id = out["report"]["id"]
            print(f"\n  Neon before approval: {get_report(report_id)['status']}")
            print(f"  (pausing {PAUSE_S}s, then resuming with 'approve' in a NEW process)")
            time.sleep(PAUSE_S)
            child = subprocess.run([sys.executable, "-m", "scripts.try_graph", "--resume", session_id, "approve"],
                                   capture_output=True, text=True, encoding="utf-8",
                                   cwd=Path(__file__).resolve().parents[1])
            if child.returncode != 0:
                ok, why = False, f"resume process failed: {child.stderr.strip()[-500:]}"
            else:
                resumed = json.loads(child.stdout.strip().splitlines()[-1])
                print(f"\n=== (d, resumed in new process) status {resumed['status']}, "
                      f"report {resumed['report']['status']}, error {resumed['error']}")
                print(f"  final answer: {short(resumed['answer_text'], 900)}")
                print(f"  final-answer checks: unverified numbers {resumed['unverified_numbers']}, "
                      f"citations {resumed['unverified_citations']}")
                fin = resumed["usage"]["final"]
                if fin:   # only the new call: the rest was counted when the request paused
                    print(f"  final (new process): {fmt_usage(fin)}; latency {resumed['usage']['latency_ms']} ms")
                    spent += fin["total_tokens"]
                    cached += fin["tokens_cached"]
                row = get_report(report_id)
                print(f"  Neon after approval: status={row['status']} decided_at={row['decided_at']} "
                      f"note={row['decision_note']!r}")
                ok = resumed["status"] == "done" and row["status"] == "approved" and row["decided_at"] is not None
                why = f"paused, resumed in a new process; Neon status {row['status']}"
        print(f"  ({key}) {'PASS' if ok else 'FAIL'}: {why}")
        results.append((key, ok))

    print("\n=== Summary")
    for key, ok in results:
        print(f"  ({key}) {'PASS' if ok else 'FAIL'}")
    print(f"passed {sum(ok for _, ok in results)}/{len(results)}; tokens {spent} (cached {cached}); "
          f"budget {TOKEN_BUDGET}: {'OK' if spent <= TOKEN_BUDGET else 'OVER'}")
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--resume":
        sys.exit(resume_child(sys.argv[2], sys.argv[3]))
    if len(sys.argv) == 3 and sys.argv[1] == "--only":
        sys.exit(main(sys.argv[2]))
    sys.exit(main())

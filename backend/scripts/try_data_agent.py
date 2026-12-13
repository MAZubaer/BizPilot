"""Ask the data agent 5 questions with REAL LLM calls and check the answers against ground_truth.json.

Run from backend/:  .venv\\Scripts\\python -m scripts.try_data_agent
Keys are loaded from the repo-root .env into the environment (never printed).
A question passes when its answer names the right thing and has a number within 1% of the truth.
"""

import json
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

from app import config
from app.agents.data_agent import run_data_agent
from app.guardrails import extract_numbers

PAUSE_S = 60          # Groq free tier: 8K tokens/minute, and one question uses ~5-7K tokens
TOLERANCE = 0.01      # numbers must be within 1% of the ground truth


def close(value: float, truth: float) -> bool:
    return abs(abs(value) - abs(truth)) <= TOLERANCE * abs(truth)


def has_number_near(answer: str, truths: list[float]) -> bool:
    return any(close(n["value"], t) for n in extract_numbers(answer) for t in truths)


def check_named_number(answer, names, truths, what):
    """The answer must mention every name in `names` and contain one of `truths` (within 1%)."""
    names = [names] if isinstance(names, str) else names
    missing = [n for n in names if n.lower() not in answer.lower()]
    if missing:
        return False, f"does not mention {', '.join(missing)}"
    if not has_number_near(answer, truths):
        return False, f"no number within 1% of {what}"
    return True, f"mentions {', '.join(names)} and {what}"


def check_textiles_chart(out, truth):
    """A line chart whose 2026 points match the true monthly Textiles revenue within 1%."""
    lines = [c for c in out["charts"] if c.get("type") == "line"]
    if not lines:
        return False, "no line chart"
    chart = lines[0]
    y_key = chart["series"][0]["dataKey"]
    points = {str(row[chart["xKey"]]): row[y_key] for row in chart["data"]}
    months = [m for m in truth if m.startswith("2026")]
    missing = [m for m in months if m not in points]
    if missing:
        return False, f"chart is missing months {missing}"
    wrong = [m for m in months if not close(points[m], truth[m])]
    if wrong:
        return False, f"chart values off by >1% for {wrong}"
    return True, f"line chart, {len(months)} months of 2026 match within 1%"


def build_questions(gt):
    p1 = gt["P1_target_miss_last_quarter"]["missed_targets"][0]
    p3 = gt["P3_consumer_goods_growth"]
    p4 = gt["P4_falling_products_last_6_months"]["falling_products"][0]
    p6 = gt["P6_textiles_top_region"]
    return [
        ("a", "Which region missed its sales target last quarter, and by how much?",
         lambda out: check_named_number(out["answer_text"], [p1["region"], p1["division"]],
                                        [p1["shortfall_pct"], p1["shortfall_bdt"]],
                                        f"{p1['shortfall_pct']}% / {p1['shortfall_bdt']:,} BDT")),
        ("b", "Show the monthly Textiles sales trend for 2026 as a line chart.",
         lambda out: check_textiles_chart(out, gt["P2_textiles_eid_peaks"]["monthly_revenue_bdt"])),
        ("c", "How fast are Consumer Goods sales growing per month?",
         lambda out: check_named_number(out["answer_text"], "Consumer Goods", [p3["monthly_growth_pct_trend_fit"],
                                                                 p3["monthly_growth_pct_first_to_last"]],
                                        f"{p3['monthly_growth_pct_trend_fit']}%/month")),
        ("d", "Which product's sales are falling over the last 6 months?",
         lambda out: check_named_number(out["answer_text"], p4["product"], [p4["change_pct"]],
                                        f"{p4['change_pct']}%")),
        ("e", "Which region sells the most Textiles?",
         lambda out: (p6["top_region"].lower() in out["answer_text"].lower(),
                      f"{'mentions' if p6['top_region'].lower() in out['answer_text'].lower() else 'does not mention'} "
                      f"{p6['top_region']}")),
    ]


def short(value, limit=160) -> str:
    text = json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + "..."


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
    import os
    print("Keys set:", {k: bool(os.environ.get(k)) for k in ("GROQ_API_KEY", "GEMINI_API_KEY")})
    gt = json.loads(config.GROUND_TRUTH_PATH.read_text(encoding="utf-8"))

    totals = {"passed": 0, "tokens_in": 0, "tokens_cached": 0, "tokens_out": 0, "latency_ms": 0,
              "llm_calls": 0, "tool_calls": 0, "repairs": 0}
    questions = build_questions(gt)
    for i, (key, question, check) in enumerate(questions):
        if i:
            print(f"\n(pausing {PAUSE_S}s for the Groq tokens-per-minute limit)")
            time.sleep(PAUSE_S)
        out = run_data_agent(question)
        passed, reason = check(out)
        unverified = out["unverified_numbers"]  # still unverified after the agent's repair turn
        if passed and unverified:  # every number must come from a tool result
            passed, reason = False, f"{reason}, but numbers not found in tool results: {unverified}"
        usage = out["usage"]
        print(f"\n=== {key}. {question}")
        print(f"{'PASS' if passed else 'FAIL'}: {reason}")
        print("Answer:", out["answer_text"] or "(empty)")
        if out["error"]:
            print("Error:", out["error"])
        for call in out["tool_calls"]:
            status = "ok" if call["ok"] else f"ERROR {call.get('error')}"
            print(f"  tool {call.get('result_id', '-')} {call['tool']} {short(call['args'])} -> {status} "
                  f"({call.get('latency_ms', 0)} ms)")
        for c in out["charts"]:
            print(f"  chart: {c['type']} '{c.get('title', '')}' with {len(c['data'])} points")
        print(f"  numbers: {len(out['numbers_used'])} found, unverified: {unverified or 'none'}; "
              f"repair turn: {'flagged ' + str(out['repair']['flagged_numbers']) if out['repair'] else 'no'}")
        if out["repair"]:
            print("  draft before repair:", out["repair"]["draft"])
        for c in usage["llm_calls"]:
            print(f"  llm {c['model']} ok={c['ok']} in={c['tokens_in']} (cached {c['tokens_cached']}) out={c['tokens_out']} "
                  f"{c['latency_ms']} ms{'  ' + c['error'] if c['error'] else ''}")
        print(f"  tokens {usage['tokens_in']} in (cached {usage['tokens_cached']}) + {usage['tokens_out']} out "
              f"= {usage['total_tokens']}; "
              f"latency {usage['latency_ms']} ms; models {usage['models']}")

        totals["passed"] += passed
        totals["tokens_in"] += usage["tokens_in"]
        totals["tokens_out"] += usage["tokens_out"]
        totals["tokens_cached"] += usage["tokens_cached"]
        totals["latency_ms"] += usage["latency_ms"]
        totals["llm_calls"] += len(usage["llm_calls"])
        totals["tool_calls"] += len(out["tool_calls"])
        totals["repairs"] += out["repair"] is not None

    print("\n=== Totals")
    print(f"passed {totals['passed']}/{len(questions)}; tokens {totals['tokens_in']} in "
          f"(cached {totals['tokens_cached']}) + {totals['tokens_out']} out = "
          f"{totals['tokens_in'] + totals['tokens_out']}; LLM calls {totals['llm_calls']}; "
          f"tool calls {totals['tool_calls']}; repair turns {totals['repairs']}; agent time {totals['latency_ms'] / 1000:.1f} s")
    return 0 if totals["passed"] == len(questions) else 1


if __name__ == "__main__":
    sys.exit(main())

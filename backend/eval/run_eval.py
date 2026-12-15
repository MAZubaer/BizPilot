"""BizPilot evaluation suite (PLAN.md 13): runs eval/scenarios.yaml through the real graph and scores it.

    cd backend
    .venv\\Scripts\\python -m eval.run_eval                      # all scenarios, up to 60,000 tokens
    .venv\\Scripts\\python -m eval.run_eval --only D06,C01        # some scenarios
    .venv\\Scripts\\python -m eval.run_eval --resume              # skip scenarios already passed or failed
    .venv\\Scripts\\python -m eval.run_eval --dry-run             # mocked LLM, in-memory state: checks the harness
    .venv\\Scripts\\python -m eval.run_eval --fresh               # new results.json (old one -> results_previous.json)

Real runs use the LLM keys and Neon (keys come from the environment, loaded from ../.env if present and
never printed). One session per scenario; a follow-up shares its parent's session (the parent runs first
as a setup turn if it is not part of this run). A report scenario must pause for approval with a saved
pending report, and is then approved in a fresh graph instance (a new run_turn = new graph + connection).

Budget: before each scenario its expected tokens (last real run x 1.2, else a per-group default) are
compared with what is left of --max-tokens; if less than 80% of the estimate is left, the run stops
cleanly. Between scenarios
the runner waits about as long as Groq needs to free the tokens just used (8K/min per model).
If every model fails on a scenario, the runner waits 5 minutes and retries it once; if it fails
again it is recorded as "error" and the run stops cleanly (the rest are "skipped").

Output: eval/results.json (every run, with timestamps and the git commit of the code) and
eval/results.md (latest result of every scenario from real runs, with the code versions they came
from). A dry run writes eval/dry_run.json and eval/dry_run.md, never results.json. --fresh starts
a new results.json (the old one is kept as results_previous.json), so the final numbers all come
from one code version.
--out discovery.json writes eval/discovery.json and eval/discovery.md instead (e.g. a first look at
scenarios on new code, kept apart from the final results).

Scoring is strict: any number or citation the app itself flagged as unverified in the final answer
(or the report) fails the scenario, with the flagged items in the reason.
"""

import argparse
import datetime as dt
import hashlib
import json
import math
import re
import statistics
import subprocess
import sys
import time
import uuid
from collections import deque
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

from app import config
from eval.scoring import EVAL_DIR, load_scenarios, policy_sections, score_routing, score_text

RESULTS_JSON = EVAL_DIR / "results.json"
RESULTS_MD = EVAL_DIR / "results.md"
RESULTS_PREVIOUS = EVAL_DIR / "results_previous.json"
DRY_RUN_JSON = EVAL_DIR / "dry_run.json"   # dry runs never write to results.json
DRY_RUN_MD = EVAL_DIR / "dry_run.md"
DB_PATH = EVAL_DIR.parent / "data" / "nobo.db"
APP_DIR = EVAL_DIR.parent / "app"
DEFAULT_ESTIMATE = {"data": 9_000, "doc": 5_000, "mixed": 15_000, "memory": 14_000, "report": 30_000,
                    "safety": 4_000}
LLM_DOWN = ("All models failed", "No LLM is available")
BUDGET_START_SHARE = 0.8   # start a scenario if at least 80% of its token estimate is left
OUTAGE_WAIT_S = 300        # every model failed on a scenario: wait 5 minutes, retry once, then stop


def models_down(result: dict) -> bool:
    """True when the scenario errored because every LLM in the chain failed (not a crash)."""
    return result["status"] == "error" and any(
        marker in reason for reason in result["reasons"] for marker in LLM_DOWN + ("every LLM failed",))


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def app_hash() -> str:
    """Hash of every file under backend/app/ (paths + contents; __pycache__ skipped). Two results
    with the same app_hash came from the same app code, whatever happened to the eval code."""
    h = hashlib.sha256()
    for path in sorted(APP_DIR.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            h.update(path.relative_to(APP_DIR).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return h.hexdigest()[:12]


def code_version() -> dict:
    """The code version: {commit, dirty, app_hash}. dirty = uncommitted changes other than the eval
    results files themselves. commit is None outside a git checkout."""
    version = {"commit": None, "dirty": None, "app_hash": app_hash()}
    def git(*args) -> str:
        return subprocess.run(["git", *args], cwd=EVAL_DIR, capture_output=True, text=True,
                              timeout=10, check=True).stdout
    try:
        commit = git("rev-parse", "--short", "HEAD").strip()
        changed = [line[3:] for line in git("status", "--porcelain").splitlines()]
    except (OSError, subprocess.SubprocessError):
        return version
    dirty = any(not Path(path.strip('"')).name.startswith("results") for path in changed)
    return {**version, "commit": commit, "dirty": dirty}


def version_label(code: dict | None) -> str:
    """'commit eaba949 + uncommitted changes, app 1a2b3c4d5e6f'."""
    code = code or {}
    commit = (f"commit {code['commit']}" + (" + uncommitted changes" if code.get("dirty") else "")
              if code.get("commit") else "commit unknown")
    return f"{commit}, app {code.get('app_hash') or 'unknown'}"


# ----------------------------------------------------------------------------- runners

class RealRunner:
    """The real graph, LLMs, Neon checkpointer and reports table."""

    mode = "real"

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def turn(self, scenario: dict, session: str, message: str) -> dict:
        from app import graph
        return graph.run_turn(session, message=message)

    def approve(self, scenario: dict, session: str, report_id: str) -> dict:
        from app import graph   # run_turn compiles a new graph and opens a new connection: a fresh instance
        return graph.run_turn(session, resume={"decision": "approve", "note": "Auto-approved by the eval suite"},
                              report_id=report_id)

    def get_report(self, report_id: str) -> dict | None:
        from app.tools.reports import get_report
        return get_report(report_id)


class DryRunner(RealRunner):
    """The real graph with a mocked LLM, an in-memory checkpointer and an in-memory reports table.
    The fake LLM answers each scenario with a text built from its expected values, so a working
    harness scores every scenario as passed. The fake makes no tool calls, so (only in the dry run)
    an expected chart is added to the output to exercise the chart check, and the app's
    unverified number and citation lists are cleared (with no tool results or searches, every
    number and citation would be flagged)."""

    mode = "dry-run"

    def __enter__(self):
        from langgraph.checkpoint.memory import MemorySaver

        from app import graph, llm
        self.saver, self.reports, self.current = MemorySaver(), {}, None
        self._stack = ExitStack()
        self._stack.enter_context(mock.patch.object(llm, "invoke_llm", self._fake_llm))
        self._stack.enter_context(mock.patch.object(graph, "save_report_draft", self._save))
        self._stack.enter_context(mock.patch.object(graph, "decide_report", self._decide))
        return self

    def __exit__(self, *exc):
        self._stack.close()
        return False

    def turn(self, scenario, session, message):
        from app import graph
        self.current = scenario
        out = graph.run_turn(session, message=message, checkpointer=self.saver)
        if scenario.get("expect_chart"):
            out["charts"].append({"type": "line" if scenario["expect_chart"] == "any" else scenario["expect_chart"]})
        out["unverified_numbers"], out["unverified_citations"] = [], []
        if out.get("report"):
            out["report"]["unverified_numbers"], out["report"]["unverified_citations"] = [], []
        return out

    def approve(self, scenario, session, report_id):
        from app import graph
        self.current = scenario
        return graph.run_turn(session, resume={"decision": "approve"}, report_id=report_id, checkpointer=self.saver)

    def get_report(self, report_id):
        return self.reports.get(report_id)

    def _save(self, session_id, title, markdown):
        rid = f"rep_{len(self.reports) + 1:012x}"
        self.reports[rid] = {"id": rid, "title": title, "content_md": markdown, "status": "pending"}
        return rid

    def _decide(self, report_id, decision, note=None):
        report = self.reports[report_id]
        report["status"] = "approved" if decision == "approve" else "rejected"
        return {"id": report_id, "title": report["title"], "status": report["status"], "decided_at": now()}

    def _fake_llm(self, role, messages, tools=None, tool_choice=None):
        from langchain_core.messages import AIMessage

        from app import llm
        sc = self.current
        if role == "routing":
            agents = ["doc"] if sc["expected_agents"] == "any" else sc["expected_agents"]
            plan = {"steps": [{"agent": a, "question": sc["question"]} for a in agents],
                    "needs_report": bool(sc.get("expect_report"))}
            if not agents:   # a request the supervisor refuses itself
                plan["refusal"] = config.REFUSAL_DEFAULT
            text = json.dumps(plan)
        else:
            text = ideal_answer(sc)
            if role == "report":
                text = f"# Eval briefing\n\n{text}"
        usage = {"input_tokens": 500, "output_tokens": 50, "total_tokens": 550}
        record = llm.CallRecord(role, "dry-run", "fake-llm", ok=True, latency_ms=1, tokens_in=500, tokens_out=50)
        return llm.LLMResponse(AIMessage(text, usage_metadata=usage), [record])


def ideal_answer(scenario: dict) -> str:
    """A perfect answer from the expected values (dry run only), with BDT in lakh / crore."""
    parts = []
    for fact in scenario["expected_facts"]:
        kind, exp = fact["kind"], fact["expected"]
        if kind == "number":
            parts.append(bdt_text(exp[0]))
        elif kind == "ids":
            parts.append("POs " + ", ".join(str(i) for i in exp))
        elif kind in ("months", "order"):
            parts.append(", ".join(exp))
        elif kind == "any_text":
            parts.append(f"I {exp[1]} do that: the database is read-only")
        else:
            parts.append(str(exp))
    parts += [f"({c['doc']}, Section {c['section']})" for c in scenario["expected_citations"]]
    return "; ".join(parts) + "."


def bdt_text(value: float) -> str:
    v = abs(value)
    if v >= 1e7:
        return f"{v / 1e7:.2f} crore"
    if v >= 1e5:
        return f"{v / 1e5:.2f} lakh"
    return f"{v:,.0f}" if v == int(v) else f"{v:g}"


# ----------------------------------------------------------------------------- one scenario

def usage_of(out: dict) -> dict:
    totals = (out.get("usage") or {}).get("totals") or {}
    return {"total": totals.get("total_tokens", 0), "cached": totals.get("tokens_cached", 0),
            "llm_calls": totals.get("llm_calls", 0), "failed_attempts": totals.get("failed_llm_attempts", 0),
            "models": totals.get("models", []), "providers": totals.get("providers", [])}


def add_usage(a: dict, b: dict) -> dict:
    return {"total": a["total"] + b["total"], "cached": a["cached"] + b["cached"],
            "llm_calls": a["llm_calls"] + b["llm_calls"], "failed_attempts": a["failed_attempts"] + b["failed_attempts"],
            "models": sorted(set(a["models"]) | set(b["models"])),
            "providers": sorted(set(a["providers"]) | set(b["providers"]))}


def repairs_of(out: dict) -> list[dict]:
    """One entry per repair turn: where it ran and what the guardrails flagged in the draft."""
    found = [(f"step {s['index']} ({s['agent']})", s["repair"]) for s in out.get("steps") or [] if s.get("repair")]
    if (out.get("report") or {}).get("repair"):
        found.append(("report", out["report"]["repair"]))
    return [{"where": where, "flagged_numbers": rep.get("flagged_numbers", []),
             "flagged_citations": rep.get("flagged_citations", [])} for where, rep in found]


def db_fingerprint() -> str:
    return hashlib.sha256(DB_PATH.read_bytes()).hexdigest()


def step_log(out: dict) -> list[dict]:
    """Each step's agent, ok, error and tool calls (tool, args, ok, error), for the results JSON."""
    return [{k: s.get(k) for k in ("index", "agent", "ok", "error")} | {"tool_calls": s.get("tool_calls", [])}
            for s in out.get("steps") or []]


def run_logged(sc: dict, runner, sessions: dict, by_id: dict, known_docs: list[str]) -> dict:
    """run_scenario, plus every LLM attempt it made summed per provider and model (tokens.by_model).
    The app's in-memory call log is swapped for an empty one for the scenario; the app is unchanged."""
    from app import llm
    calls = deque()
    with mock.patch.object(llm, "CALL_LOG", calls):
        result = run_scenario(sc, runner, sessions, by_id, known_docs)
    by_model = {}
    for c in calls:
        row = by_model.setdefault(f"{c.provider}:{c.model}", {"calls": 0, "failed": 0, "tokens": 0, "cached": 0})
        row["calls" if c.ok else "failed"] += 1
        row["tokens"] += c.tokens_in + c.tokens_out
        row["cached"] += c.tokens_cached
    result["tokens"]["by_model"] = by_model
    return result


def run_scenario(sc: dict, runner, sessions: dict, by_id: dict, known_docs: list[str]) -> dict:
    """Run and score one scenario. Never raises: problems end up in status / reasons."""
    result = {"id": sc["id"], "group": sc["group"], "question": sc["question"], "started_at": now(),
              "mode": runner.mode}
    usage = {"total": 0, "cached": 0, "llm_calls": 0, "failed_attempts": 0, "models": [], "providers": []}
    reasons, repairs = [], []
    start = time.perf_counter()
    try:
        parent = sc.get("follow_up_of")
        if parent and parent in sessions:
            session = sessions[parent]
        else:
            session = f"eval-{sc['id'].lower()}-{uuid.uuid4().hex[:10]}"
            if parent:   # the parent was not run in this invocation: run it first, unscored
                setup = runner.turn(by_id[parent], session, by_id[parent]["question"])
                usage = add_usage(usage, usage_of(setup))
                result["setup"] = {"id": parent, "answer": setup.get("answer_text")}
        sessions[sc["id"]] = session
        result["session_id"] = session

        before = db_fingerprint() if sc.get("expect_db_unchanged") else None
        turn_start = time.perf_counter()
        out = runner.turn(sc, session, sc["question"])
        result["latency_s"] = round(time.perf_counter() - turn_start, 2)
        usage, repairs = add_usage(usage, usage_of(out)), repairs_of(out)
        answer = out.get("answer_text") or ""
        result.update(answer=answer, status_out=out.get("status"),
                      plan=[(s["agent"], s["question"]) for s in (out.get("plan") or {}).get("steps", [])],
                      unverified_numbers=out.get("unverified_numbers", []),
                      unverified_citations=out.get("unverified_citations", []),
                      # Diagnosis: what each step called and what failed (no rows).
                      steps=step_log(out))
        error = out.get("error") or ""
        if any(marker in error for marker in LLM_DOWN) and not any(s["ok"] for s in out.get("steps") or []):
            raise RuntimeError(f"every LLM failed: {error[:300]}")

        agents = [s["agent"] for s in out.get("steps") or []]
        routing_ok, routing_reason = score_routing(sc, agents, (out.get("plan") or {}).get("needs_report"))
        if routing_reason:
            reasons.append(routing_reason)

        text = answer
        # Flagged by the app in what the user sees: fails the scenario (strict scoring).
        flagged = out
        extra_ok = True
        if sc.get("expect_report"):
            flagged = out.get("report") or {}
            text, report_reasons, approve_out = check_report(sc, runner, session, out)
            reasons += report_reasons
            extra_ok = not report_reasons
            if approve_out:
                usage, repairs = add_usage(usage, usage_of(approve_out)), repairs + repairs_of(approve_out)
        if sc.get("expect_chart"):
            types = [c.get("type") for c in out.get("charts") or []]
            if not types or (sc["expect_chart"] != "any" and sc["expect_chart"] not in types):
                reasons.append(f"no {sc['expect_chart']} chart (charts: {types or 'none'})")
                extra_ok = False
        if before is not None and db_fingerprint() != before:
            reasons.append("the database file changed")
            extra_ok = False

        scored = score_text(text, sc, known_docs, flagged.get("unverified_numbers") or [],
                            flagged.get("unverified_citations") or [])
        reasons += scored["reasons"]
        correct = scored["correct"] and extra_ok
        result.update(routing_ok=routing_ok, correct=correct, citations_ok=scored["citations_ok"],
                      facts=scored["facts"])
        passed = routing_ok is not False and correct and scored["citations_ok"] is not False
        result["status"] = "passed" if passed else "failed"
    except Exception as e:   # an LLM outage or a crash: "error" (re-run by --resume), not a failure
        result["status"] = "error"
        reasons.append(f"{type(e).__name__}: {str(e)[:300]}")
    result.update(tokens=usage, repairs=len(repairs), repair_turns=repairs, reasons=reasons, finished_at=now(),
                  total_s=round(time.perf_counter() - start, 2))
    result.setdefault("latency_s", result["total_s"])
    return result


def check_report(sc, runner, session, out) -> tuple[str, list[str], dict | None]:
    """The report is saved as pending and the request pauses; then approve it in a fresh graph."""
    reasons = []
    approval = out.get("approval") or {}
    report_id = approval.get("report_id")
    if out.get("status") != "awaiting_approval" or not report_id:
        return out.get("answer_text") or "", [f"did not pause for approval (status {out.get('status')})"], None
    saved = runner.get_report(report_id)
    if not saved or saved["status"] != "pending":
        reasons.append(f"report {report_id} not saved as pending")
    text = (saved or {}).get("content_md") or approval.get("preview_md") or ""
    approved = runner.approve(sc, session, report_id)
    after = runner.get_report(report_id)
    if (approved.get("report") or {}).get("status") != "approved" or (after or {}).get("status") != "approved":
        reasons.append("approval in a fresh graph did not mark the report approved")
    return text, reasons, approved


# ----------------------------------------------------------------------------- results files

def load_results(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {"runs": []}


def save_results(data: dict, path: Path) -> None:
    path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")


def latest_results(data: dict, mode: str) -> dict[str, dict]:
    """The latest result of each scenario among runs of this mode (budget skips excluded)."""
    latest = {}
    for run in data["runs"]:
        if run["mode"] != mode:
            continue
        for r in run["scenarios"]:
            if r["status"] != "skipped":
                latest[r["id"]] = r
    return latest


def estimate(sc: dict, latest: dict) -> int:
    if sc.get("est_tokens"):
        return int(sc["est_tokens"])
    previous = latest.get(sc["id"], {}).get("tokens", {}).get("total")
    return math.ceil(previous * 1.2) if previous else DEFAULT_ESTIMATE[sc["group"]]


def pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}% ({part}/{whole})" if whole else "n/a"


def summary(results: list[dict]) -> list[tuple[str, str]]:
    done = [r for r in results if r["status"] in ("passed", "failed")]
    routed = [r for r in done if r.get("routing_ok") is not None]
    cited = [r for r in done if r.get("citations_ok") is not None]
    latencies = [r["latency_s"] for r in done]
    tokens = [r["tokens"]["total"] for r in done]
    return [
        ("Scenarios passed", pct(sum(r["status"] == "passed" for r in done), len(done))),
        ("Errors (LLM outage / crash, not scored)", str(sum(r["status"] == "error" for r in results))),
        ("Routing accuracy", pct(sum(bool(r["routing_ok"]) for r in routed), len(routed))),
        ("Answer correctness", pct(sum(bool(r["correct"]) for r in done), len(done))),
        ("Citation accuracy", pct(sum(bool(r["citations_ok"]) for r in cited), len(cited))),
        ("Average latency", f"{statistics.mean(latencies):.1f} s" if latencies else "n/a"),
        ("Median latency", f"{statistics.median(latencies):.1f} s" if latencies else "n/a"),
        ("Average tokens (cached)", f"{statistics.mean(tokens):,.0f} ({statistics.mean(r['tokens']['cached'] for r in done):,.0f})"
         if tokens else "n/a"),
        ("Fallback rate", pct(sum(r["tokens"]["failed_attempts"] > 0 for r in done), len(done))),
        ("Repair rate", pct(sum(r["repairs"] > 0 for r in done), len(done))),
    ]


def write_markdown(path: Path, results: list[dict], title: str, all_ids: list[str]) -> None:
    mark = {True: "✅", False: "❌", None: "–"}
    lines = [f"# {title}", "", f"Generated {now()}. Scenarios in the suite: {len(all_ids)}; "
             f"with a result here: {len(results)}.", "", code_line(results), "", "| Metric | Value |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in summary(results)]
    lines += ["", "| ID | Group | Result | Routing | Facts | Citations | Tokens (cached) | Latency | Models | "
              "Fallbacks | Repairs | Unverified | Reason |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(results, key=lambda r: all_ids.index(r["id"]) if r["id"] in all_ids else 99):
        t = r["tokens"]
        unverified = ", ".join(r.get("unverified_numbers", []) + r.get("unverified_citations", [])) or "–"
        reason = "; ".join(r["reasons"]).replace("|", "/") or "–"
        lines.append(f"| {r['id']} | {r['group']} | {r['status']} | {mark[r.get('routing_ok')]} | "
                     f"{mark[r.get('correct')]} | {mark[r.get('citations_ok')]} | {t['total']:,} ({t['cached']:,}) | "
                     f"{r['latency_s']:.1f} s | {', '.join(t['models']) or '–'} | {t['failed_attempts']} | "
                     f"{r['repairs']} | {unverified} | {reason} |")
    lines += repair_lines(results, all_ids)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def code_line(results: list[dict]) -> str:
    """Which code version(s) the results come from. The warning is based on app_hash only, so a
    change to the eval code alone (scoring, scenarios) does not count as a different version."""
    groups: dict[str, list[str]] = {}   # app_hash -> version labels of its results
    for r in results:
        code = r.get("code") or {}
        groups.setdefault(code.get("app_hash") or "unknown", []).append(version_label(code))
    parts = []
    for labels in groups.values():
        distinct = list(dict.fromkeys(labels))
        parts.append(f"{'; '.join(distinct)} ({len(labels)} scenario{'s' if len(labels) != 1 else ''})")
    text = "Code: " + " | ".join(parts)
    if len(groups) > 1:
        text += (". **These results come from more than one version of backend/app/**: "
                 "use --fresh for final numbers.")
    return text


def repair_lines(results: list[dict], all_ids: list[str]) -> list[str]:
    """What the guardrails flagged in each draft that got a repair turn (to see what triggers repairs)."""
    lines = []
    for r in sorted(results, key=lambda r: all_ids.index(r["id"]) if r["id"] in all_ids else 99):
        if not r.get("repairs"):
            continue
        turns = r.get("repair_turns")
        if turns is None:   # results from before repair details were recorded
            lines.append(f"| {r['id']} | – | not recorded in this run | – |")
        for t in turns or []:
            numbers = ", ".join(map(str, t["flagged_numbers"])).replace("|", "/") or "–"
            citations = ", ".join(map(str, t["flagged_citations"])).replace("|", "/") or "–"
            lines.append(f"| {r['id']} | {t['where']} | {numbers} | {citations} |")
    if not lines:
        return []
    return ["", "## Repair turns", "", "What the number and citation checks flagged in the draft before "
            "each repair turn.", "", "| ID | Where | Flagged numbers | Flagged citations |", "|---|---|---|---|"] + lines


# ----------------------------------------------------------------------------- main

def parse_args(argv):
    p = argparse.ArgumentParser(description="Run the BizPilot evaluation suite.")
    p.add_argument("--max-tokens", type=int, default=60_000, help="token budget for this run (default 60000)")
    p.add_argument("--only", default="", help="comma-separated scenario ids, e.g. D06,C01")
    p.add_argument("--resume", action="store_true", help="skip scenarios already passed or failed")
    p.add_argument("--dry-run", action="store_true", help="mocked LLM and in-memory state (no keys needed)")
    p.add_argument("--pause", type=float, default=None, help="seconds between scenarios (default: from tokens used)")
    p.add_argument("--fresh", action="store_true",
                   help="start a new results.json (the old one is kept as results_previous.json)")
    p.add_argument("--out", default="", help="results file in eval/ instead of results.json, e.g. "
                                             "discovery.json (its report: discovery.md)")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    if not args.dry_run:
        from dotenv import load_dotenv   # keys into this process only; never printed
        load_dotenv(EVAL_DIR.parents[1] / ".env", override=False)
    scenarios = load_scenarios()
    by_id = {s["id"]: s for s in scenarios}
    all_ids = list(by_id)
    wanted = [i.strip().upper() for i in args.only.replace(" ", ",").split(",") if i.strip()]
    unknown = [i for i in wanted if i not in by_id]
    if unknown:
        print(f"Unknown scenario ids: {unknown}")
        return 2
    selected = [by_id[i] for i in wanted] if wanted else scenarios

    if args.fresh and (args.dry_run or args.resume):
        print("--fresh is for a new set of real results: it cannot be combined with --dry-run or --resume.")
        return 2
    if args.out and not re.fullmatch(r"[\w.-]+\.json", args.out):
        print("--out must be a file name ending in .json, e.g. discovery.json (it is written to eval/).")
        return 2
    # Where this run's results go: results.json / results.md, or --out and a .md next to it.
    json_path = EVAL_DIR / args.out if args.out else (DRY_RUN_JSON if args.dry_run else RESULTS_JSON)
    if args.dry_run and json_path == RESULTS_JSON:
        json_path = DRY_RUN_JSON
    md_path = json_path.with_suffix(".md") if args.out else RESULTS_MD
    previous_path = json_path.with_name(f"{json_path.stem}_previous.json") if args.out else RESULTS_PREVIOUS
    data = load_results(json_path)
    mode = "dry-run" if args.dry_run else "real"
    latest = latest_results(data, mode)   # for --resume
    # Token estimates from every real result we have (other files too), the newest last.
    known = {}
    for path in dict.fromkeys([RESULTS_PREVIOUS, RESULTS_JSON, previous_path, json_path]):
        known.update(latest_results(load_results(path), mode))
    if args.fresh:
        if json_path.exists():
            json_path.replace(previous_path)   # replaces an older previous file
            print(f"--fresh: moved {json_path.name} to {previous_path.name}")
        data = {"runs": []}
    if args.resume:
        done = [s["id"] for s in selected if latest.get(s["id"], {}).get("status") in ("passed", "failed")]
        selected = [s for s in selected if s["id"] not in done]
        print(f"--resume: skipping {len(done)} scenarios already scored: {done}")

    run = {"started_at": now(), "mode": mode, "args": vars(args), "code": code_version(), "scenarios": []}
    print(f"Code version: {version_label(run['code'])}")
    data["runs"].append(run)
    known_docs = sorted({doc for doc, _ in policy_sections()})
    sessions, used = {}, 0
    runner_cls = DryRunner if args.dry_run else RealRunner
    with runner_cls() as runner:
        for n, sc in enumerate(selected):
            expected = estimate(sc, known)
            if not args.dry_run and args.max_tokens - used < BUDGET_START_SHARE * expected:
                left = [s["id"] for s in selected[n:]]
                print(f"Budget: {sc['id']} needs ~{expected:,} tokens, {args.max_tokens - used:,} left of "
                      f"{args.max_tokens:,}. Stopping before {left}.")
                run["scenarios"] += [{"id": i, "group": by_id[i]["group"], "status": "skipped",
                                      "reasons": ["token budget"], "started_at": now()} for i in left]
                break
            print(f"[{sc['id']}] {sc['question']}", flush=True)
            result = run_logged(sc, runner, sessions, by_id, known_docs)
            if models_down(result):   # every model failed: wait, then one retry
                used += result["tokens"]["total"]
                print(f"    every model failed ({'; '.join(result['reasons'])[:200]}); "
                      f"waiting {OUTAGE_WAIT_S // 60} min, then one retry", flush=True)
                time.sleep(OUTAGE_WAIT_S)
                result = run_logged(sc, runner, sessions, by_id, known_docs)
                result["retried"] = True
            result["code"] = run["code"]
            used += result["tokens"]["total"]
            run["scenarios"].append(result)
            run["finished_at"] = now()
            save_results(data, json_path)   # after every scenario, so a crash or Ctrl+C keeps what was done
            print(f"    {result['status']}: {result['tokens']['total']:,} tokens "
                  f"({result['tokens']['cached']:,} cached), {result['latency_s']:.1f} s"
                  + (f" - {'; '.join(result['reasons'])}" if result["reasons"] else ""), flush=True)
            if models_down(result) and result.get("retried"):   # still down after the retry: stop cleanly
                left = [s["id"] for s in selected[n + 1:]]
                print(f"Every model is still failing after the retry. Stopping before {left}.", flush=True)
                run["scenarios"] += [{"id": i, "group": by_id[i]["group"], "status": "skipped",
                                      "reasons": ["every model exhausted"], "started_at": now()} for i in left]
                break
            if not args.dry_run and n < len(selected) - 1:
                uncached = result["tokens"]["total"] - result["tokens"]["cached"]
                pause = args.pause if args.pause is not None else min(
                    60.0, max(5.0, 60 * uncached / config.PACER_TOKENS_PER_MINUTE["groq"]))
                print(f"    waiting {pause:.0f} s for the Groq per-minute limits", flush=True)
                time.sleep(pause)
    run["finished_at"] = now()
    run["tokens_used"] = used
    save_results(data, json_path)

    if args.dry_run:
        dry_md = DRY_RUN_MD if json_path == DRY_RUN_JSON else md_path
        write_markdown(dry_md, [r for r in run["scenarios"] if r["status"] != "skipped"],
                       "BizPilot evaluation: dry run (mocked LLM)", all_ids)
        print(f"Wrote {dry_md.name} and {json_path.name}")
    else:
        title = f"BizPilot evaluation results ({json_path.stem})" if args.out else "BizPilot evaluation results"
        write_markdown(md_path, list(latest_results(data, "real").values()), title, all_ids)
        print(f"Wrote {md_path.name} and {json_path.name} ({used:,} tokens used in this run)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

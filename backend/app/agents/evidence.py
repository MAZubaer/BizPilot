"""Step results in the supervisor graph: how they are stored, summarised and checked.

A "step result" is a plain-JSON dict (it is saved in the checkpointer):
    {index, agent, question, ok, answer_text, error, charts, sources,
     tool_results {result_id: full result}, summaries [str], hits [retrieved sections],
     unverified_numbers, unverified_citations, repair, usage,
     tool_calls [{tool, args, ok, error}] (for diagnosis: what was called and what failed, no rows)}

- step_context(): short summary of earlier steps, given to the next step's agent (for a data step
  also the doc steps' sections as a "Rules to check" list: rules_to_check()).
- evidence_text(): the step results the report and final-answer LLM may use.
- check_text(): numbers must come from tool results of ANY step, retrieved policy text, the user's
  request or a step question; citations must be sections that a doc step retrieved.
"""

import json

from app import config
from app.guardrails import check_citations, unverified_values


def jsonable(value):
    """Plain JSON types only (numpy numbers, dates... become str/float), safe for the checkpointer."""
    return json.loads(json.dumps(value, default=str))


def tool_call_log(calls: list[dict]) -> list[dict]:
    """Each tool call without its result rows: {tool, args, ok, error}."""
    return [{"tool": c["tool"], "args": c.get("args"), "ok": bool(c.get("ok")), "error": c.get("error")}
            for c in calls]


def step_from_data(index: int, question: str, out: dict) -> dict:
    ok_calls = [c for c in out["tool_calls"] if c["ok"]]
    summaries = []
    for c in ok_calls:
        result = c["result"]
        if c["tool"] == "analyse":
            summaries.append(result["summary"] + (f" ({result['note']})" if result.get("note") else ""))
        elif c["tool"] == "sql_query":
            rows = json.dumps(result["rows"][:10], default=str, separators=(",", ":"))
            summaries.append(f"query returned {result['row_count']} rows; first rows: {rows}")
        elif c["tool"] == "calculator":
            summaries.append(f"{result['expression']} = {result['result']}")
    failed = bool(out["error"]) or (out["tool_calls"] and not ok_calls)
    return jsonable({
        "index": index, "agent": "data", "question": question, "ok": not failed,
        "answer_text": out["answer_text"], "error": out["error"] or ("every tool call failed" if failed else None),
        "charts": out["charts"], "sources": [],
        # What the agent's model was shown (max 30 rows + summaries), not the full rows: the number
        # check of the report and final answer uses only numbers that some model actually saw.
        "tool_results": {f"s{index}.{c['result_id']}": c.get("view", c["result"]) for c in ok_calls},
        "summaries": summaries, "hits": [],
        "unverified_numbers": out["unverified_numbers"], "unverified_citations": [],
        "repair": out["repair"], "usage": out["usage"], "tool_calls": tool_call_log(out["tool_calls"]),
    })


def step_from_doc(index: int, question: str, out: dict) -> dict:
    ok_calls = [c for c in out["tool_calls"] if c["ok"]]
    failed = bool(out["error"]) or (out["tool_calls"] and not ok_calls)
    return jsonable({
        "index": index, "agent": "doc", "question": question, "ok": not failed,
        "answer_text": out["answer_text"], "error": out["error"] or ("every search failed" if failed else None),
        "charts": [], "sources": out["sources"], "tool_results": {}, "summaries": [],
        "hits": out["retrieved"], "unverified_numbers": out["unverified_numbers"],
        "unverified_citations": out["unverified_citations"], "repair": out["repair"], "usage": out["usage"],
        "tool_calls": tool_call_log(out["tool_calls"]),
    })


def rules_to_check(steps: list[dict]) -> list[dict]:
    """The rule list of the doc steps: every section their answers cite, in order, once:
    [{doc_name, section, title}]. A data step after them must check each one (or say why not)."""
    rules, seen = [], set()
    for s in steps:
        if s["agent"] != "doc" or not s["ok"]:
            continue
        for src in s["sources"]:
            key = (src["doc_name"], src["section"])
            if src.get("cited") and key not in seen:
                seen.add(key)
                rules.append({"doc_name": src["doc_name"], "section": src["section"], "title": src.get("title") or ""})
    return rules


def checks_records(step: dict) -> bool:
    """A data step that looked at database records (not only the calculator, e.g. 2500 x 3 nights)."""
    return step["agent"] == "data" and any(c["tool"] in ("sql_query", "analyse") for c in step["tool_calls"])


def checklist(rules: list[dict]) -> str:
    """'Rules to check ...: 1. §3.1 approval limits; 2. §4.1 three-quotation rule.'"""
    items = [f"{i}. §{r['section']} {r['title'].lower()}".rstrip() for i, r in enumerate(rules, 1)]
    return ("Rules to check (when checking records against the policy; check each one, or write "
            "\"Not checked: Section <number> - <reason>\"): " + "; ".join(items) + ".")


def step_context(steps: list[dict], for_data: bool = False) -> str | None:
    """'Step 1 (doc): question -> result' for each earlier step; each result cut to STEP_CONTEXT_MAX_CHARS.
    for_data: also the doc steps' sections as a numbered checklist for the data step."""
    if not steps:
        return None
    parts = []
    for s in steps:
        text = s["answer_text"] if s["ok"] else f"(failed: {s['error']})"
        parts.append(f"Step {s['index']} ({s['agent']}): {s['question']}\nResult: {text[:config.STEP_CONTEXT_MAX_CHARS]}")
    rules = rules_to_check(steps) if for_data else []
    if rules:
        parts.append(checklist(rules))
    return "\n\n".join(parts)


def evidence_text(steps: list[dict], report: dict | None = None) -> str:
    """Step answers plus tool summaries and cited policy text, within EVIDENCE_MAX_CHARS."""
    per_step = config.EVIDENCE_MAX_CHARS // max(len(steps), 1)
    blocks = []
    for s in steps:
        lines = [f"STEP {s['index']} ({s['agent']}): {s['question']}",
                 f"Answer: {s['answer_text'] if s['ok'] else 'FAILED: ' + str(s['error'])}"]
        lines += [f"- tool result: {t}" for t in s["summaries"]]
        cited = {(src["doc_name"], src["section"]) for src in s["sources"] if src.get("cited", True)}
        lines += [f"- policy text ({h['doc_name']}, Section {h['section']}): {h['content']}"
                  for h in s["hits"] if (h["doc_name"], h["section"]) in cited]
        blocks.append("\n".join(lines)[:per_step])
    if report:
        blocks.append(f"REPORT: \"{report['title']}\", status: {report.get('status') or 'not saved'}")
    return "\n\n".join(blocks)


def number_pool(steps: list[dict], request: str | None = None) -> dict:
    """Everything numbers may come from: every step's tool results and retrieved policy text, plus
    the numbers in the user's request and the step questions ("more than 5%", "3 nights")."""
    pool = {"request": [t for t in [request, *(s["question"] for s in steps)] if t]}
    for s in steps:
        pool.update(s["tool_results"])
        if s["hits"]:
            pool[f"s{s['index']}.policy"] = [h["content"] for h in s["hits"]]
    return pool


def all_hits(steps: list[dict]) -> list[dict]:
    return [h for s in steps for h in s["hits"]]


def check_text(text: str, steps: list[dict], request: str | None = None) -> tuple[list[str], list[str]]:
    """(unverified numbers and record ids, unverified citations) of a text written from the step results."""
    numbers = unverified_values(text, number_pool(steps, request))   # also wrong record ids ("PO 114")
    citations = [c["text"] for c in check_citations(text, all_hits(steps)) if not c["verified"]]
    return numbers, citations

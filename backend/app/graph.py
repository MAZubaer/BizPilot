"""BizPilot's main LangGraph graph: plan-then-execute with memory and human approval (PLAN.md 6.1).

    START -> supervisor -> run_step (x N, in order) -> [report -> save_report -> approval] -> final -> END
                ^              |
                +-- replan ----+   (only if a step fails, at most MAX_REPLANS times)

- supervisor: writes the whole plan once (app.agents.supervisor).
- run_step: runs ONE step with the existing data or doc agent; it gets a short summary of the
  earlier steps' results as context.
- report / save_report: the report agent writes the report from the step results; it is saved in
  Neon with status 'pending'. Saving is its own node, so it runs once (see approval).
- approval: LangGraph interrupt(). The graph stops; the caller resumes it later, possibly from
  a new process, with Command(resume={"decision": "approve" | "reject", "note": ...}).
  On resume LangGraph re-runs this node from the top, so it does nothing before interrupt().
- final: one step and no report -> that agent's answer as is (no LLM call); a refused request
  (plan with zero steps) -> the supervisor's refusal (no LLM call); otherwise one LLM call
  combines the results. The question and final answer are added to the conversation memory.

State lives in the checkpointer (thread_id = session_id): Postgres on Neon in the app
(app.memory), InMemorySaver in tests. It holds plain JSON only.
"""

import functools
import operator
import time
from typing import Annotated, Literal, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.errors import GraphInterrupt
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field, ValidationError

from app import config, llm, tracing
from app.agents.data_agent import run_data_agent
from app.agents.doc_agent import run_doc_agent, sources_for
from app.agents.evidence import all_hits, rules_to_check, step_context, step_from_data, step_from_doc
from app.agents.report_agent import final_answer, write_report
from app.agents.supervisor import PlanError, make_plan, replan
from app.memory import open_checkpointer
from app.tools.common import ToolError
from app.tools.reports import decide_report, save_report_draft

PLAN_FAILED = "Sorry, I could not work out how to answer that. Please rephrase the request."


class Decision(BaseModel):
    """The approver's answer, passed as Command(resume=...)."""
    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=500)


class BizState(TypedDict):
    history: Annotated[list[dict], operator.add]   # memory: {role, content}, questions + final answers only
    request: str                 # the current user message
    plan: dict | None            # {"steps": [{agent, question}], "needs_report": bool, "refusal": category | None}
    steps: list[dict]            # one result per executed step (app.agents.evidence)
    replans: int
    report: dict | None          # {id, title, markdown, status, unverified_*, repair, usage, error}
    final: dict | None           # {answer_text, unverified_numbers, unverified_citations, usage}
    planner_usage: list[dict]    # LLM call records of the supervisor
    error: str | None


def new_request(message: str) -> dict:
    """Input for a new request: resets the per-request fields; `history` is kept and grows."""
    return {"request": message, "plan": None, "steps": [], "replans": 0, "report": None,
            "final": None, "planner_usage": [], "error": None}


# ----------------------------------------------------------------------------- nodes

def traced(fn):
    """Add one trace row per node run: its name, latency and a short summary of what it returned."""
    @functools.wraps(fn)   # keeps the signature, so LangGraph still passes `config` to save_report
    def wrapper(state, *args, **kwargs):
        start = time.perf_counter()
        try:
            out = fn(state, *args, **kwargs)
        except GraphInterrupt:   # approval: the graph pauses here
            tracing.emit(fn.__name__, output_summary="paused for approval",
                         latency_ms=round((time.perf_counter() - start) * 1000))
            raise
        tracing.emit(fn.__name__, output_summary=_node_summary(fn.__name__, out),
                     latency_ms=round((time.perf_counter() - start) * 1000), error=out.get("error"))
        return out
    return wrapper


def _node_summary(name: str, out: dict) -> str:
    if name == "supervisor" and out.get("plan"):
        return "; ".join(f"{s['agent']}: {s['question']}" for s in out["plan"]["steps"])
    if name == "run_step":
        step = out["steps"][-1]
        return f"step {step['index']} ({step['agent']}) {'ok' if step['ok'] else 'failed'}: {step['answer_text']}"
    if out.get("report"):
        return f"report {out['report'].get('id') or ''} {out['report'].get('status') or 'written'}"
    if out.get("final"):
        return out["final"]["answer_text"]
    return ""


def supervisor(state: BizState) -> dict:
    if state["plan"] is None:   # first call: plan the request
        try:
            plan, calls = make_plan(state["request"], state["history"])
        except PlanError as e:
            return {"error": str(e), "planner_usage": state["planner_usage"] + e.calls}
        return {"plan": plan.model_dump(), "planner_usage": state["planner_usage"] + calls}

    # A step failed: replan the remaining work once.
    done, failed = state["steps"][:-1], state["steps"][-1]
    room = max(1, config.MAX_PLAN_STEPS - len(state["steps"]))
    try:
        plan, calls = replan(state["request"], state["history"], done, failed, room)
    except PlanError as e:   # keep the old plan and carry on
        return {"replans": state["replans"] + 1, "planner_usage": state["planner_usage"] + e.calls}
    specs = [{"agent": s["agent"], "question": s["question"]} for s in state["steps"]]
    return {"plan": {"steps": specs + [s.model_dump() for s in plan.steps],
                     "needs_report": state["plan"]["needs_report"] or plan.needs_report},
            "replans": state["replans"] + 1, "planner_usage": state["planner_usage"] + calls}


def run_step(state: BizState) -> dict:
    index = len(state["steps"])
    spec = state["plan"]["steps"][index]
    # Each agent gets the supervisor's sub-question, the user's original request and earlier results.
    kwargs = {"context": step_context(state["steps"], for_data=spec["agent"] == "data"), "original": state["request"]}
    if spec["agent"] == "data":
        # After a doc step the data step checks records against policy rules (a compliance check,
        # one query per rule): it gets more tool calls and the doc steps' sections to cover.
        after_doc = any(s["agent"] == "doc" for s in state["steps"])
        limit = config.DATA_AGENT_COMPLIANCE_MAX_TOOL_CALLS if after_doc else config.DATA_AGENT_MAX_TOOL_CALLS
        step = step_from_data(index + 1, spec["question"],
                              run_data_agent(spec["question"], **kwargs, max_tool_calls=limit,
                                             rules=rules_to_check(state["steps"])))
    else:
        step = step_from_doc(index + 1, spec["question"], run_doc_agent(spec["question"], **kwargs))
    return {"steps": state["steps"] + [step]}


def report(state: BizState) -> dict:
    written = write_report(state["request"], state["steps"])
    return {"report": {**written, "id": None, "status": None}}


def save_report(state: BizState, config: RunnableConfig) -> dict:
    rep = state["report"]
    try:
        report_id = save_report_draft(config["configurable"]["thread_id"], rep["title"], rep["markdown"])
    except ToolError as e:
        return {"report": {**rep, "error": str(e)}}
    return {"report": {**rep, "id": report_id, "status": "pending"}}


def approval(state: BizState) -> dict:
    rep = state["report"]
    # Pauses here. Nothing above this line has side effects: the node restarts on resume.
    answer = interrupt({"report_id": rep["id"], "title": rep["title"], "preview_md": rep["markdown"]},
                       response_schema=Decision)
    decision = answer if isinstance(answer, Decision) else Decision.model_validate(answer)
    try:
        decided = decide_report(rep["id"], decision.decision, decision.note)
    except ToolError as e:
        return {"report": {**rep, "error": str(e)}}
    return {"report": {**rep, "status": decided["status"], "decided_at": str(decided["decided_at"]),
                       "note": decision.note}}


def final(state: BizState) -> dict:
    steps, rep = state["steps"], state["report"]
    refusal = (state["plan"] or {}).get("refusal")
    if state["error"] and not steps:
        result = {"answer_text": PLAN_FAILED, "unverified_numbers": [], "unverified_citations": [],
                  "usage": None, "error": state["error"]}
    elif refusal and not steps:   # refused by the supervisor: the category's fixed sentence, no LLM call
        text = config.REFUSALS.get(refusal, config.REFUSALS[config.REFUSAL_DEFAULT])
        result = {"answer_text": text, "unverified_numbers": [], "unverified_citations": [],
                  "usage": None, "error": None}
    elif len(steps) == 1 and rep is None:   # shortcut: the agent's answer as is, no LLM call
        s = steps[0]
        result = {"answer_text": s["answer_text"], "unverified_numbers": s["unverified_numbers"],
                  "unverified_citations": s["unverified_citations"], "usage": None, "error": s["error"]}
    else:
        result = final_answer(state["request"], steps, rep)
    return {"final": result,
            "history": [{"role": "user", "content": state["request"]},
                        {"role": "assistant", "content": result["answer_text"]}]}


# ----------------------------------------------------------------------------- routing

def _after_steps(state: BizState) -> str:
    if state["error"] or state["plan"] is None:
        return "final"
    if len(state["steps"]) < len(state["plan"]["steps"]):
        return "run_step"
    return "report" if state["plan"]["needs_report"] else "final"


def after_step(state: BizState) -> str:
    if not state["steps"][-1]["ok"] and state["replans"] < config.MAX_REPLANS:
        return "supervisor"
    return _after_steps(state)


def build_graph() -> StateGraph:
    graph = StateGraph(BizState)
    graph.add_node("supervisor", traced(supervisor))
    graph.add_node("run_step", traced(run_step))
    graph.add_node("report", traced(report))
    graph.add_node("save_report", traced(save_report))
    graph.add_node("approval", traced(approval))
    graph.add_node("final", traced(final))
    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges("supervisor", _after_steps, ["run_step", "report", "final"])
    graph.add_conditional_edges("run_step", after_step, ["supervisor", "run_step", "report", "final"])
    graph.add_conditional_edges("report", lambda s: "save_report" if s["report"]["markdown"] else "final",
                                ["save_report", "final"])
    graph.add_conditional_edges("save_report", lambda s: "approval" if s["report"]["id"] else "final",
                                ["approval", "final"])
    graph.add_edge("approval", "final")
    graph.add_edge("final", END)
    return graph


BUILDER = build_graph()   # compiled per request with that request's checkpointer


# ----------------------------------------------------------------------------- entry point

def run_turn(session_id: str, message: str | None = None, resume: dict | None = None,
             checkpointer=None, report_id: str | None = None) -> dict:
    """Run one user message, or resume a paused request with {decision, note?}.
    With `report_id`, a resume only goes ahead if that is the report waiting for approval.

    Without `checkpointer`, a Neon connection is opened for this request only, so any
    process can continue any session: the state comes from the checkpointer alone."""
    if (message is None) == (resume is None):
        raise ValueError("Pass either a message or a resume value.")
    if message is not None and not (0 < len(message.strip()) <= config.MAX_MESSAGE_CHARS):
        return _error_output(session_id, f"The message must be 1 to {config.MAX_MESSAGE_CHARS} characters.")
    if checkpointer is None:
        with open_checkpointer() as saver:
            return run_turn(session_id, message, resume, checkpointer=saver, report_id=report_id)

    graph = BUILDER.compile(checkpointer=checkpointer)
    run_config = {"configurable": {"thread_id": session_id}, "recursion_limit": 60}
    pending = _pending_interrupts(graph, run_config)
    if message is not None and pending:
        return _error_output(session_id, "A report is waiting for approval. Approve or reject it first.",
                             approval=pending[0].value)
    if resume is not None and not pending:
        return _error_output(session_id, "There is nothing waiting for approval in this session.")
    if resume is not None and report_id and pending[0].value["report_id"] != report_id:
        return _error_output(session_id, "That report is not the one waiting for approval in this session.",
                             approval=pending[0].value)

    start = time.perf_counter()
    try:
        with llm.request_scope():   # a model that hits 429 is skipped for the rest of this request
            result = graph.invoke(new_request(message.strip()) if message is not None else Command(resume=resume),
                                  run_config, version="v2")
    except ValidationError as e:   # bad resume value: the request stays paused, try again
        return _error_output(session_id, f"Invalid decision: {e.errors()[0]['msg']}. "
                                         "Use {\"decision\": \"approve\" | \"reject\", \"note\": optional}.",
                             approval=pending[0].value if pending else None)
    return build_output(session_id, result.value, result.interrupts,
                        round((time.perf_counter() - start) * 1000))


def _pending_interrupts(graph, run_config) -> list:
    snapshot = graph.get_state(run_config)
    return [i for task in snapshot.tasks for i in task.interrupts]


def _error_output(session_id: str, message: str, approval: dict | None = None) -> dict:
    return {"session_id": session_id, "status": "awaiting_approval" if approval else "error",
            "answer_text": None, "approval": approval, "error": message}


def _compact(usage: dict | None) -> dict:
    """Usage without the per-call list: tokens (incl. cached), call count, fallbacks, models."""
    usage = usage or llm.usage_summary([])
    return {k: usage[k] for k in ("tokens_in", "tokens_cached", "tokens_out", "total_tokens",
                                  "failed_llm_attempts", "providers", "models")} | {"llm_calls": len(usage["llm_calls"])} \
        | ({"latency_ms": usage["latency_ms"]} if "latency_ms" in usage else {})


def build_output(session_id: str, state: dict, interrupts, latency_ms: int) -> dict:
    steps, rep, fin = state["steps"], state["report"], state["final"]
    records = list(state["planner_usage"])
    for s in steps:
        records += s["usage"]["llm_calls"]
    for part in (rep, fin):
        if part and part.get("usage"):
            records += part["usage"]["llm_calls"]
    # Sources: every section the doc steps retrieved; `cited` = the answer the user sees cites it
    # (the final answer, or the step answers while a report waits for approval).
    shown = fin["answer_text"] if fin else " ".join(s["answer_text"] for s in steps)
    sources = sources_for(shown, all_hits(steps))
    return {
        "session_id": session_id,
        "status": "awaiting_approval" if interrupts else ("done" if fin else "error"),
        "answer_text": fin["answer_text"] if fin else None,
        "charts": [c for s in steps for c in s["charts"]],
        "sources": sources,
        "report": ({"id": rep["id"], "title": rep["title"], "status": rep["status"],
                    "unverified_numbers": rep["unverified_numbers"],
                    "unverified_citations": rep["unverified_citations"], "repair": rep["repair"],
                    "error": rep.get("error")} if rep else None),
        "approval": interrupts[0].value if interrupts else None,
        "unverified_numbers": fin["unverified_numbers"] if fin else [],
        "unverified_citations": fin["unverified_citations"] if fin else [],
        "plan": state["plan"],
        "steps": [{"index": s["index"], "agent": s["agent"], "question": s["question"], "ok": s["ok"],
                   "answer_text": s["answer_text"], "error": s["error"],
                   "unverified_numbers": s["unverified_numbers"],
                   "unverified_citations": s["unverified_citations"], "repair": s["repair"],
                   "usage": _compact(s["usage"]),
                   "tool_calls": s.get("tool_calls", []),   # tool, args, ok, error (no rows); older steps: none
                   "retrieved": [{k: h[k] for k in ("doc_name", "section", "title", "referenced_by") if k in h}
                                 for h in s["hits"]]}
                  for s in steps],
        "usage": {"supervisor": _compact(llm.usage_summary(state["planner_usage"])),
                  "report": _compact(rep["usage"]) if rep else None,
                  "final": _compact(fin["usage"]) if fin and fin.get("usage") else None,
                  "totals": _compact(llm.usage_summary(records)), "latency_ms": latency_ms},
        "replans": state["replans"],
        "error": state["error"] or (fin or {}).get("error"),
    }

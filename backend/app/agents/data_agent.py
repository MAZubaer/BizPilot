"""Data agent: a LangGraph tool-calling loop over sql_query, analyse, calculator and chart_spec.

Graph:  START -> model -> (tool call?) -> tools -> model -> ... -> check -> (repair?) -> model -> END

- The model only sees each tool's compact `llm_view` (max 30 rows + summary). Full rows and
  chart specs stay in the graph state and are returned for the frontend.
- Every tool result gets an id (r1, r2, ...). chart_spec takes that id instead of the rows,
  so the model never has to copy data (fewer tokens, no copied-wrong numbers).
- At most DATA_AGENT_MAX_TOOL_CALLS tool calls per question. After that the model is called
  without tools and told to answer with what it has.
- Tool errors go back to the model as the tool result, so it can fix its arguments.
- Numbers guardrail: if the answer has numbers that no tool returned, the model gets ONE repair
  turn (with one extra tool call allowed). Numbers still unverified after that are returned in
  `unverified_numbers` so the frontend can flag them.
"""

import json
import operator
import time
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field, ValidationError, field_validator

from app import config, llm
from app.guardrails import check_numbers
from app.prompts import data_agent_prompt
from app.tools.analyse import analyse
from app.tools.calculator import calculate
from app.tools.charts import chart_spec
from app.tools.common import ToolError
from app.tools.sql_tools import sql_query

# ----------------------------------------------------------------------------- tool arguments


class SqlQueryArgs(BaseModel):
    query: str = Field(description="One read-only SQLite SELECT. Aggregate with GROUP BY; max 200 rows.")


class FilterArg(BaseModel):
    column: str = Field(description="Column to filter, e.g. division, region, product, month")
    values: list[str] = Field(description="Keep rows whose column equals one of these values")


class AnalyseArgs(BaseModel):
    operation: Literal["sum", "mean", "rank", "growth_pct", "trend", "compare_to_target"]
    metric: str = Field("revenue_bdt", description="Numeric column, usually revenue_bdt or units_sold")
    group_by: list[str] = Field(default_factory=list, description="e.g. ['region'] or ['division', 'region']")
    filters: list[FilterArg] = Field(default_factory=list)
    from_month: str | None = Field(None, description="'YYYY-MM', inclusive; required for growth_pct and trend")
    to_month: str | None = Field(None, description="'YYYY-MM', inclusive; required for growth_pct and trend")
    source_sql: str | None = Field(None, description="Optional SELECT for other tables; default is the sales view")

    @field_validator("filters", mode="before")
    @classmethod
    def accept_dict_filters(cls, value):
        """Be lenient: {'division': 'Textiles'} is turned into [{column, values}]."""
        if isinstance(value, dict):
            return [{"column": k, "values": v if isinstance(v, list) else [v]} for k, v in value.items()]
        return value


class CalculatorArgs(BaseModel):
    expression: str = Field(description="Numbers and + - * / ( ) only, e.g. '0.15 * 5,00,000'")


class ChartSpecArgs(BaseModel):
    result_id: str = Field(description="result_id of an earlier sql_query or analyse result, e.g. 'r1'")
    chart_type: Literal["bar", "line", "pie"]
    x_key: str = Field(description="Column for the x axis (or pie labels), e.g. 'month' or 'region'")
    y_keys: list[str] = Field(description="Numeric column(s) to plot")
    title: str = ""


def _tool(name: str, description: str, args: type[BaseModel]) -> dict:
    schema = convert_to_openai_tool(args)
    schema["function"].update(name=name, description=description)
    return schema


TOOL_ARGS = {"sql_query": SqlQueryArgs, "analyse": AnalyseArgs,
             "calculator": CalculatorArgs, "chart_spec": ChartSpecArgs}
TOOLS = [
    _tool("sql_query", "Run one read-only SELECT on the Nobo Industries database.", SqlQueryArgs),
    _tool("analyse", "Predefined analysis of the sales data (or a source_sql): sum, mean, rank, "
                     "growth_pct, trend (monthly series + avg monthly growth), compare_to_target.",
          AnalyseArgs),
    _tool("calculator", "Exact arithmetic on numbers from earlier results.", CalculatorArgs),
    _tool("chart_spec", "Make a bar, line or pie chart from an earlier result (by result_id).",
          ChartSpecArgs),
]

FINAL_ANSWER_NOTE = ("No more tool calls are allowed. Answer now in plain text using only the tool "
                     "results above. If something could not be done, say so briefly.")
REPAIR_NOTE = ("Check your answer: these numbers are not in any tool result: {numbers}. Rewrite the full "
               "answer: remove them or replace them with numbers that appear in the tool results. You may "
               "make one more tool call if you need a number you do not have yet. Do not mention this check.")

# ----------------------------------------------------------------------------- tool execution


def execute_tool(name: str, raw_args: dict, results: dict) -> tuple[dict, dict, dict | None]:
    """Run one tool. Returns (full output for the UI, compact view for the LLM, chart or None)."""
    if name not in TOOL_ARGS:
        raise ToolError(f"Unknown tool '{name}'. Available tools: {list(TOOL_ARGS)}.")
    try:
        args = TOOL_ARGS[name].model_validate(raw_args or {})
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
        raise ToolError(f"Invalid arguments for {name}: {problems}") from None

    if name == "sql_query":
        out = sql_query(args.query)
        view = {"sql": out["sql"], "truncated": out["truncated"], **out["llm_view"]}
        return out, view, None
    if name == "analyse":
        request = args.model_dump(exclude={"filters"}, exclude_none=True)
        request["filters"] = {f.column: f.values for f in args.filters}
        out = analyse(request)
        view = {**out["llm_view"], "operation": out["operation"], "summary": out["summary"],
                "column_stats": out["llm_view"]["summary"]}
        if "note" in out:  # e.g. "No from_month given: used 2025-01 to 2026-11"
            view["note"] = out["note"]
        return out, view, None
    if name == "calculator":
        out = {"expression": args.expression, "result": calculate(args.expression)}
        return out, out, None
    # chart_spec: look up the rows of an earlier result by id
    if args.result_id not in results:
        raise ToolError(f"Unknown result_id '{args.result_id}'. Available: {sorted(results)}.")
    source = results[args.result_id]
    rows = source.get("table") or source.get("rows") or []
    spec = chart_spec(rows, args.chart_type, args.x_key, args.y_keys, args.title)
    view = {"chart_created": True, "type": spec["type"], "points": len(spec["data"]),
            "y_keys": args.y_keys}
    return spec, view, spec


# ----------------------------------------------------------------------------- graph


def _merge(a: dict, b: dict) -> dict:
    return {**a, **b}


class DataAgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    tool_calls_used: int
    model_calls: int
    results: Annotated[dict[str, Any], _merge]   # result_id -> full tool output
    charts: Annotated[list[dict], operator.add]
    tool_log: Annotated[list[dict], operator.add]
    llm_calls: Annotated[list[dict], operator.add]
    tool_limit: int        # DATA_AGENT_MAX_TOOL_CALLS; the repair turn allows one more call
    repaired: bool         # the one repair turn has been used
    draft_answer: str      # the answer before the repair turn (kept if the repair call fails)
    error: str | None


def call_model(state: DataAgentState) -> dict:
    budget_left = state["tool_calls_used"] < state["tool_limit"]
    messages = [SystemMessage(data_agent_prompt()), *state["messages"]]
    if not budget_left:
        # Out of tool calls: send no tools at all. (gpt-oss on Groq can still emit a tool call with
        # tool_choice="none", which Groq rejects with a 400 "tool_use_failed".)
        messages.append(HumanMessage(FINAL_ANSWER_NOTE))
    try:
        response = llm.invoke_llm("data", messages, tools=TOOLS if budget_left else None)
    except llm.LLMUnavailableError as e:
        reply = AIMessage("Sorry, the AI service is busy or unavailable right now. "
                          "Please try again in a minute.")
        return {"messages": [reply], "model_calls": state["model_calls"] + 1,
                "llm_calls": llm.records_as_dicts(e.calls), "error": str(e)}
    return {"messages": [response.message], "model_calls": state["model_calls"] + 1,
            "llm_calls": llm.records_as_dicts(response.calls)}


def run_tools(state: DataAgentState) -> dict:
    used, limit = state["tool_calls_used"], state["tool_limit"]
    messages, results, charts, log = [], {}, [], []
    for call in state["messages"][-1].tool_calls:
        if used >= limit:
            content = {"error": f"Tool call limit ({limit}) reached; this "
                                "call was not run. Answer now with the results you already have."}
            messages.append(ToolMessage(json.dumps(content), tool_call_id=call["id"],
                                        name=call["name"], status="error"))
            log.append({"tool": call["name"], "args": call["args"], "ok": False, "skipped": True,
                        "error": content["error"]})
            continue
        used += 1
        result_id = f"r{used}"
        start = time.perf_counter()
        entry = {"result_id": result_id, "tool": call["name"], "args": call["args"]}
        try:
            full, view, chart = execute_tool(call["name"], call["args"], {**state["results"], **results})
            results[result_id] = full
            if chart:
                charts.append(chart)
            content, status = {"result_id": result_id, **view}, "success"
            entry.update(ok=True, result=full)
        except ToolError as e:
            content, status = {"error": str(e)}, "error"
            entry.update(ok=False, error=str(e))
        except Exception as e:  # unexpected bug: still tell the model instead of crashing
            content, status = {"error": f"The tool failed: {type(e).__name__}: {e}"}, "error"
            entry.update(ok=False, error=content["error"])
        entry["latency_ms"] = round((time.perf_counter() - start) * 1000)
        messages.append(ToolMessage(json.dumps(content, default=str, separators=(",", ":")),
                                    tool_call_id=call["id"], name=call["name"], status=status))
        log.append(entry)
    return {"messages": messages, "tool_calls_used": used, "results": results,
            "charts": charts, "tool_log": log}


def _unverified(answer: str, results: dict) -> list[str]:
    return [n["text"] for n in check_numbers(answer, results) if not n["verified"]]


def check_answer(state: DataAgentState) -> dict:
    """Numbers guardrail: one repair turn if the answer has numbers that no tool returned."""
    answer = state["messages"][-1].text
    unverified = _unverified(answer, state["results"])
    if (not unverified or state["repaired"]
            or state["model_calls"] >= config.DATA_AGENT_MAX_MODEL_CALLS):
        return {}
    note = REPAIR_NOTE.format(numbers=", ".join(unverified))
    return {"messages": [HumanMessage(note)], "repaired": True, "draft_answer": answer,
            "tool_limit": state["tool_calls_used"] + 1}


def after_model(state: DataAgentState) -> str:
    last = state["messages"][-1]
    if state["error"] or not isinstance(last, AIMessage):
        return END
    if last.tool_calls:
        return "tools" if state["model_calls"] < config.DATA_AGENT_MAX_MODEL_CALLS else END
    return "check"


def after_check(state: DataAgentState) -> str:
    # check_answer adds a repair message only when the model should try again
    return "model" if isinstance(state["messages"][-1], HumanMessage) else END


def build_graph():
    graph = StateGraph(DataAgentState)
    graph.add_node("model", call_model)
    graph.add_node("tools", run_tools)
    graph.add_node("check", check_answer)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", after_model, ["tools", "check", END])
    graph.add_edge("tools", "model")
    graph.add_conditional_edges("check", after_check, ["model", END])
    return graph.compile()


GRAPH = build_graph()


def run_data_agent(question: str, history: list[BaseMessage] | None = None) -> dict:
    """Answer one data question. Returns answer_text, numbers_used, unverified_numbers,
    repair_attempted, charts, tool_calls, usage and error."""
    start = time.perf_counter()
    state = GRAPH.invoke(
        {"messages": [*(history or []), HumanMessage(question)], "tool_calls_used": 0,
         "model_calls": 0, "results": {}, "charts": [], "tool_log": [], "llm_calls": [],
         "tool_limit": config.DATA_AGENT_MAX_TOOL_CALLS, "repaired": False, "draft_answer": "",
         "error": None},
        {"recursion_limit": 4 * config.DATA_AGENT_MAX_MODEL_CALLS},
    )
    final = state["messages"][-1]
    answer = final.text if isinstance(final, AIMessage) and not final.tool_calls else ""
    if state["draft_answer"] and (state["error"] or not answer.strip()):
        answer = state["draft_answer"]  # the repair turn failed: keep the first answer
    if not answer.strip():
        answer = "I could not finish this analysis within the tool-call limit. Please ask a narrower question."
    calls = state["llm_calls"]
    ok_calls = [c for c in calls if c["ok"]]
    numbers = check_numbers(answer, state["results"])
    return {
        "answer_text": answer.strip(),
        "numbers_used": numbers,
        "unverified_numbers": [n["text"] for n in numbers if not n["verified"]],  # for the UI to flag
        "repair_attempted": state["repaired"],
        "charts": state["charts"],
        "tool_calls": state["tool_log"],
        "usage": {
            "llm_calls": calls,
            "models": sorted({c["model"] for c in ok_calls}),
            "failed_llm_attempts": sum(1 for c in calls if not c["ok"]),
            "tokens_in": sum(c["tokens_in"] for c in calls),
            "tokens_out": sum(c["tokens_out"] for c in calls),
            "tokens_cached": sum(c["tokens_cached"] for c in calls),  # included in tokens_in
            "total_tokens": sum(c["tokens_in"] + c["tokens_out"] for c in calls),
            "latency_ms": round((time.perf_counter() - start) * 1000),
        },
        "error": state["error"],
    }

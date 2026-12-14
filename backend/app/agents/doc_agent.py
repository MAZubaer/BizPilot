"""Doc agent: answers policy questions with citations, using doc_search only (PLAN.md 6.1, 6.4).

Graph:  START -> model -> (tool call?) -> tools -> model -> ... -> check -> (repair?) -> model -> END

- Runs on the "doc" role (gpt-oss-20b, then the other Groq model, then Gemini).
- The system prompt (app.prompts.doc_agent_prompt) is fixed and always the first message, so
  Groq's prompt cache can reuse it; the tool list is the same on every call too.
- The model sees retrieved sections only as quoted excerpts (doc_search's `quoted` text).
- At most DOC_AGENT_MAX_TOOL_CALLS searches; after that the model must answer without tools.
- Citation check: every "Policy, Section N" in the answer must be a section doc_search returned.
- Number check: every number in the answer must be in the retrieved excerpts, the question / the
  user's request or the earlier-step context. The doc agent never calculates (a total it worked
  out itself is flagged); a later data step does that with the calculator.
  If either check fails, the model gets ONE repair turn (with one extra search allowed). What is
  still unverified after that is returned in `unverified_citations` / `unverified_numbers`.
"""

import operator
import time
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field, ValidationError

from app import config, llm, tracing
from app.guardrails import check_citations, check_numbers, matching_hits
from app.prompts import doc_agent_prompt, with_context
from app.tools.doc_search import doc_search
from app.tools.common import ToolError


class DocSearchArgs(BaseModel):
    query: str = Field(description="Short key words or the question, e.g. 'purchase approval limit'.")


DOC_SEARCH_TOOL = {**convert_to_openai_tool(DocSearchArgs)}
DOC_SEARCH_TOOL["function"] = {**DOC_SEARCH_TOOL["function"], "name": "doc_search",
                               "description": "Search the company policy documents. Returns the "
                                              f"{config.DOC_SEARCH_TOP_K} most relevant numbered sections "
                                              "as quoted excerpts."}
TOOLS = [DOC_SEARCH_TOOL]

FINAL_ANSWER_NOTE = ("No more searches are allowed. Answer now in plain text using only the excerpts "
                     "above, with citations. If they do not answer the question, say so.")
REPAIR_NOTE = ("Check your answer: {problems}. Rewrite the full answer citing only returned sections and "
               "giving only numbers from the excerpts (never calculate). You may search once more if you "
               "need another section. Do not mention this check.")
BUSY_MESSAGE = "Sorry, the AI service is busy or unavailable right now. Please try again in a minute."


class DocAgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    tool_calls_used: int
    model_calls: int
    hits: Annotated[list[dict], operator.add]       # every section retrieved so far (full text)
    tool_log: Annotated[list[dict], operator.add]
    llm_calls: Annotated[list[dict], operator.add]
    tool_limit: int        # DOC_AGENT_MAX_TOOL_CALLS; the repair turn allows one more search
    repair: dict | None    # {draft, flagged_citations, flagged_numbers} once the one repair turn has run
    given: dict            # numbers may also come from these: {"request": [...], "context": str}
    error: str | None


def call_model(state: DocAgentState) -> dict:
    budget_left = state["tool_calls_used"] < state["tool_limit"]
    messages = [SystemMessage(doc_agent_prompt()), *state["messages"]]
    if not budget_left:  # no tools at all: gpt-oss may still call one under tool_choice="none"
        messages.append(HumanMessage(FINAL_ANSWER_NOTE))
    try:
        response = llm.invoke_llm("doc", messages, tools=TOOLS if budget_left else None)
    except llm.LLMUnavailableError as e:
        return {"messages": [AIMessage(BUSY_MESSAGE)], "model_calls": state["model_calls"] + 1,
                "llm_calls": llm.records_as_dicts(e.calls), "error": str(e)}
    return {"messages": [response.message], "model_calls": state["model_calls"] + 1,
            "llm_calls": llm.records_as_dicts(response.calls)}


def run_tools(state: DocAgentState) -> dict:
    used, limit = state["tool_calls_used"], state["tool_limit"]
    messages, hits, log = [], [], []
    for call in state["messages"][-1].tool_calls:
        entry: dict[str, Any] = {"tool": call["name"], "args": call["args"]}
        start = time.perf_counter()
        if used >= limit:
            content, status = f"ERROR: Search limit ({limit}) reached; this call was not run.", "error"
            entry.update(ok=False, skipped=True, error=content)
        else:
            used += 1
            try:
                if call["name"] != "doc_search":
                    raise ToolError(f"Unknown tool '{call['name']}'. The only tool is doc_search.")
                try:
                    args = DocSearchArgs.model_validate(call["args"])
                except ValidationError as e:
                    raise ToolError(f"Invalid arguments for doc_search: {e.errors()[0]['msg']}") from None
                out = doc_search(args.query)
                hits.extend(out["hits"])
                content, status = out["quoted"], "success"
                entry.update(ok=True, hits=[{k: h[k] for k in ("doc_name", "section", "title", "score")}
                                            for h in out["hits"]])
            except ToolError as e:
                content, status = f"ERROR: {e}", "error"
                entry.update(ok=False, error=str(e))
        entry["latency_ms"] = round((time.perf_counter() - start) * 1000)
        tracing.emit("doc", kind="tool", tool=call["name"], input_summary=call["args"].get("query"),
                     output_summary=[f"{h['doc_name']} {h['section']}" for h in entry.get("hits", [])],
                     latency_ms=entry["latency_ms"], error=entry.get("error"))
        messages.append(ToolMessage(content, tool_call_id=call["id"], name=call["name"], status=status))
        log.append(entry)
    return {"messages": messages, "tool_calls_used": used, "hits": hits, "tool_log": log}


def unverified_numbers(answer: str, hits: list[dict], given: dict) -> list[str]:
    """Numbers in the answer that are not in the excerpts, the question / request or the context."""
    pool = {"policy": [h["content"] for h in hits], **given}
    return [n["text"] for n in check_numbers(answer, pool) if not n["verified"]]


def check_answer(state: DocAgentState) -> dict:
    """Citation and number guardrail: one repair turn if the answer cites a section that was not
    retrieved, or has a number that is not in the excerpts (or the question)."""
    answer = state["messages"][-1].text
    citations = [c["text"] for c in check_citations(answer, state["hits"]) if not c["verified"]]
    numbers = unverified_numbers(answer, state["hits"], state["given"])
    if (not citations and not numbers) or state["repair"] \
            or state["model_calls"] >= config.DOC_AGENT_MAX_MODEL_CALLS:
        return {}
    problems = []
    if citations:
        problems.append("these citations are not among the sections doc_search returned: " + "; ".join(citations))
    if numbers:
        problems.append("these numbers are not in the excerpts: " + ", ".join(numbers))
    return {"messages": [HumanMessage(REPAIR_NOTE.format(problems=" and ".join(problems)))],
            "repair": {"draft": answer, "flagged_citations": citations, "flagged_numbers": numbers},
            "tool_limit": state["tool_calls_used"] + 1}


def after_model(state: DocAgentState) -> str:
    last = state["messages"][-1]
    if state["error"] or not isinstance(last, AIMessage):
        return END
    if last.tool_calls:
        return "tools" if state["model_calls"] < config.DOC_AGENT_MAX_MODEL_CALLS else END
    return "check"


def after_check(state: DocAgentState) -> str:
    return "model" if isinstance(state["messages"][-1], HumanMessage) else END


def build_graph():
    graph = StateGraph(DocAgentState)
    graph.add_node("model", call_model)
    graph.add_node("tools", run_tools)
    graph.add_node("check", check_answer)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", after_model, ["tools", "check", END])
    graph.add_edge("tools", "model")
    graph.add_conditional_edges("check", after_check, ["model", END])
    return graph.compile()


GRAPH = build_graph()


def sources_for(answer: str, hits: list[dict]) -> list[dict]:
    """Every retrieved section once, for the UI: first the ones the answer cites (cited=True, in
    citation order), then the other sections searched (cited=False, in retrieval order)."""
    cited, seen = [], set()
    for citation in check_citations(answer, hits):
        for h in matching_hits(citation, hits):
            if (h["doc_name"], h["section"]) not in seen:
                seen.add((h["doc_name"], h["section"]))
                cited.append(h)
    others = []
    for h in hits:
        if (h["doc_name"], h["section"]) not in seen:
            seen.add((h["doc_name"], h["section"]))
            others.append(h)
    return [_source(h, True) for h in cited] + [_source(h, False) for h in others]


def _source(hit: dict, cited: bool) -> dict:
    snippet = hit["content"][:config.DOC_SNIPPET_CHARS].rstrip()
    if len(hit["content"]) > config.DOC_SNIPPET_CHARS:
        snippet += "..."
    return {"doc_name": hit["doc_name"], "section": hit["section"], "title": hit["title"],
            "snippet": snippet, "cited": cited}


def run_doc_agent(question: str, history: list[BaseMessage] | None = None,
                  context: str | None = None, original: str | None = None) -> dict:
    """Answer one policy question. Returns answer_text, sources, retrieved (every section found,
    full text), tool_calls, usage, unverified_citations, unverified_numbers, repair ({draft,
    flagged_citations, flagged_numbers} or None) and error. `context` = results of earlier steps, passed to the model as data;
    `original` = the user's own request when `question` is a supervisor sub-question."""
    start = time.perf_counter()
    given = {"request": [t for t in (question, original) if t]} | ({"context": context} if context else {})
    with llm.request_scope():   # a model that hits 429 is skipped for the rest of this question
        state = GRAPH.invoke(
            {"messages": [*(history or []), HumanMessage(with_context(question, context, original))],
             "tool_calls_used": 0, "model_calls": 0,
             "hits": [], "tool_log": [], "llm_calls": [], "tool_limit": config.DOC_AGENT_MAX_TOOL_CALLS,
             "repair": None, "given": given, "error": None},
            {"recursion_limit": 4 * config.DOC_AGENT_MAX_MODEL_CALLS},
        )
    final = state["messages"][-1]
    answer = final.text if isinstance(final, AIMessage) and not final.tool_calls else ""
    if state["repair"] and (state["error"] or not answer.strip()):
        answer = state["repair"]["draft"]  # the repair turn failed: keep the first answer
    if not answer.strip():
        answer = "I could not find an answer within the search limit. Please ask a narrower question."
    citations = check_citations(answer, state["hits"])
    return {
        "answer_text": answer.strip(),
        "sources": sources_for(answer, state["hits"]),
        "retrieved": state["hits"],
        "tool_calls": state["tool_log"],
        "usage": {**llm.usage_summary(state["llm_calls"]),
                  "embedding_calls": sum(1 for t in state["tool_log"] if t["ok"]),  # 1 per search
                  "latency_ms": round((time.perf_counter() - start) * 1000)},
        "unverified_citations": [c["text"] for c in citations if not c["verified"]],
        "unverified_numbers": unverified_numbers(answer, state["hits"], given),
        "repair": state["repair"],
        "error": state["error"],
    }

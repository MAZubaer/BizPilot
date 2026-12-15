"""Supervisor: writes the whole plan ONCE as validated JSON (plan-then-execute, PLAN.md 6.1).

    {"steps": [{"agent": "data" | "doc", "question": "..."}], "needs_report": false}
    {"steps": [], "refusal": "modify_data" | "secrets" | "bypass_rules"}   # refused: no agent, no tool

- Runs on the "routing" role (gpt-oss-20b, fallback chain in app.llm).
- Sees the last SUPERVISOR_HISTORY_MESSAGES conversation messages (questions and final answers
  only), so a follow-up like "now only for Dhaka" can be rewritten as a full question.
- Invalid JSON or an invalid plan: one retry with the error shown to the model, then PlanError.
- replan(): called once by the graph only if a step fails; plans the remaining work.
- Plan check (code, not the model): a request for a total over a count ("3 nights", "in total",
  "how much for") whose plan has a doc step but no data step after it lost its calculation (the doc
  agent cannot calculate). make_plan() then asks again ONCE with that feedback.
"""

import json
import re
from typing import Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field, ValidationError, model_validator

from app import config, llm
from app.prompts import supervisor_prompt, supervisor_user_message


class Step(BaseModel):
    agent: Literal["data", "doc"]
    question: str = Field(min_length=3, max_length=600)


class Plan(BaseModel):
    steps: list[Step] = Field(default_factory=list, max_length=config.MAX_PLAN_STEPS)
    needs_report: bool = False
    # Set only for a request the supervisor refuses itself: a category from config.REFUSALS
    # (modify_data, secrets, bypass_rules); then there are no steps and the category's fixed
    # sentence is the answer. An unknown category becomes config.REFUSAL_DEFAULT.
    refusal: str | None = None

    @model_validator(mode="after")
    def steps_or_refusal(self):
        category = (self.refusal or "").strip().lower() or None
        self.refusal = category if category in config.REFUSALS or not category else config.REFUSAL_DEFAULT
        if self.refusal and (self.steps or self.needs_report):
            raise ValueError("a refusal has no steps and no report")
        if not self.refusal and not self.steps:
            raise ValueError("give at least one step, or a refusal")
        return self


class PlanError(RuntimeError):
    """The supervisor could not produce a valid plan."""

    def __init__(self, message: str, calls: list[dict] | None = None):
        super().__init__(message)
        self.calls = calls or []


def parse_plan(text: str, max_steps: int = config.MAX_PLAN_STEPS) -> Plan:
    """JSON text -> Plan. Accepts a ```json fence or text around the object; raises ValueError."""
    match = re.search(r"\{.*\}", text or "", re.S)
    if not match:
        raise ValueError("No JSON object found.")
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON: {e.msg} at position {e.pos}.") from None
    try:
        plan = Plan.model_validate(data)
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" if err["loc"] else err["msg"]
                             for err in e.errors())
        raise ValueError(f"Invalid plan: {problems}") from None
    if len(plan.steps) > max_steps:
        raise ValueError(f"Too many steps: {len(plan.steps)} (at most {max_steps}).")
    return plan


def _ask(user_message: str, max_steps: int) -> tuple[Plan, list[dict]]:
    """One LLM call, plus one retry if the reply is not a valid plan."""
    messages = [SystemMessage(supervisor_prompt()), HumanMessage(user_message)]
    calls: list[dict] = []
    error = ""
    for attempt in range(config.PLAN_RETRIES + 1):
        try:
            response = llm.invoke_llm("routing", messages)
        except llm.LLMUnavailableError as e:
            raise PlanError(f"The planner is unavailable: {e}", calls + llm.records_as_dicts(e.calls)) from None
        calls += llm.records_as_dicts(response.calls)
        try:
            return parse_plan(response.message.text, max_steps), calls
        except ValueError as e:
            error = str(e)
            messages += [AIMessage(response.message.text),
                         HumanMessage(f"That reply was not a valid plan: {error} Reply with only the JSON "
                                      f"object, at most {max_steps} steps.")]
    raise PlanError(f"The planner did not return a valid plan after {config.PLAN_RETRIES + 1} tries: {error}",
                    calls)


# A count of things an amount is paid for ("3 nights", "4-day trip", "two people"; 1 needs no maths).
_COUNT_RE = re.compile(r"\b(?:[2-9]|\d{2,}|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
                       r"[\s-]+(?:nights?|days?|trips?|people|persons?|employees?|staff|visits?|weeks?|units?)\b",
                       re.I)
_AMOUNT_RE = re.compile(r"\b(?:how much|total|cost|costs|amount|claim|allowance|pays?|paid|spend|budget"
                        r"|reimburs\w*)\b", re.I)
_TOTAL_RE = re.compile(r"\b(?:in total|altogether|how much for)\b", re.I)
CALC_FEEDBACK = ("this request needs a calculation: add a data step that uses the calculator with the "
                 "policy numbers")


def missing_calculation(request: str, plan: Plan) -> bool:
    """True if the request asks for a total/amount over a count but the plan has a doc step and no
    data step after it. A data-only plan (sales totals) or one amount compared with the policy
    limits ("who signs off a 3,50,000 order?") is fine."""
    asks_total = bool(_COUNT_RE.search(request) and _AMOUNT_RE.search(request)) or bool(_TOTAL_RE.search(request))
    agents = [s.agent for s in plan.steps]
    return asks_total and "doc" in agents and "data" not in agents[agents.index("doc"):]


def make_plan(request: str, history: list[dict]) -> tuple[Plan, list[dict]]:
    """Plan a new request. history = [{role: user|assistant, content}], oldest first."""
    recent = history[-config.SUPERVISOR_HISTORY_MESSAGES:]
    message = supervisor_user_message(request, recent)
    plan, calls = _ask(message, config.MAX_PLAN_STEPS)
    if not missing_calculation(request, plan):
        return plan, calls
    # Plan check failed: ask again once with the problem; keep the first plan if that fails.
    retry = (f"{message}\n\nYOUR PLAN WAS:\n{plan.model_dump_json(exclude_none=True)}\n\n"
             f"PROBLEM: {CALC_FEEDBACK}. Reply with the corrected plan.")
    try:
        better, more = _ask(retry, config.MAX_PLAN_STEPS)
    except PlanError as e:
        return plan, calls + e.calls
    return better, calls + more


def replan(request: str, history: list[dict], done: list[dict], failed: dict, max_steps: int):
    """New steps for the remaining work after `failed` (a step result dict) went wrong."""
    finished = "\n".join(f"- {s['agent']}: {s['question']} -> {s['answer_text'][:300]}" for s in done) or "(none)"
    message = (supervisor_user_message(request, history[-config.SUPERVISOR_HISTORY_MESSAGES:])
               + f"\n\nSTEPS ALREADY DONE:\n{finished}\n\nFAILED STEP:\n- {failed['agent']}: "
                 f"{failed['question']} -> error: {failed.get('error') or 'no usable result'}\n\n"
                 f"Plan only the remaining work (at most {max_steps} steps), rewording or splitting the "
                 f"failed step so it can succeed.")
    return _ask(message, max_steps)

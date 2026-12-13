"""Tests for the M6 API: /api/chat and /api/approve streams, validation, rate limit, traces.

The graph is real; the LLM, the agents and the reports table are faked (test_graph.World), the
checkpointer is in memory, and the rate limiter and trace writer are replaced. No network.
"""

import json
import time
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app import config, graph, ratelimit, tracing
from app.streaming import chunks
from test_graph import APPROVAL_HIT, REPORT_MD, World, data_out, doc_out, plan

client = TestClient(main.app)
SESSION = "session-0001"


def parse(body: str) -> list[tuple[str, object]]:
    """[(event, data)] of an SSE body; heartbeat comments come back as ("heartbeat", None)."""
    events = []
    for block in body.strip().split("\n\n"):
        if block.startswith(":"):
            events.append(("heartbeat", None))
            continue
        fields = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((fields["event"], json.loads(fields["data"])))
    return events


def kinds(events) -> list[str]:
    """Event names with repeats collapsed: trace, trace, token, token, done -> trace, token, done."""
    names = []
    for name, _ in events:
        if not names or names[-1] != name:
            names.append(name)
    return names


@pytest.fixture
def api(monkeypatch):
    world = World(monkeypatch)

    @contextmanager
    def memory():
        yield world.saver

    monkeypatch.setattr(graph, "open_checkpointer", memory)
    world.saved_traces = []
    monkeypatch.setattr(tracing, "write_traces", lambda tracer: world.saved_traces.append(list(tracer.rows)))
    world.limit_message = None
    monkeypatch.setattr(ratelimit, "check_and_count", lambda ip: world.limit_message)

    plain_save = world.save_report_draft          # the API checks the report id format: rep_ + 12 hex

    def save(session_id, title, markdown):
        rid = plain_save(session_id, title, markdown)
        new = f"rep_{int(rid[4:]):012x}"
        world.reports[new] = world.reports.pop(rid)
        return new

    monkeypatch.setattr(graph, "save_report_draft", save)
    return world


def chat(message, session=SESSION):
    response = client.post("/api/chat", json={"session_id": session, "message": message})
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
    return parse(response.text)


def text_of(events) -> str:
    return "".join(data["text"] for name, data in events if name == "token")


# ----------------------------------------------------------------------------- event order

def test_data_only_request_streams_traces_then_the_answer(api):
    api.replies["routing"] = [plan(("data", "Which division x region missed its 2026-Q3 target?"))]
    answer = "Building Materials in Khulna was 82.01% of target, short by BDT 40,410,833 in 2026-Q3."
    api.data_answers.append(data_out(answer, charts=[{"type": "bar", "data": []}]))
    events = chat("Which region missed its sales target last quarter?")
    assert kinds(events) == ["trace", "chart", "token", "done"]
    traces = [d for n, d in events if n == "trace"]
    assert [t["agent"] for t in traces] == ["supervisor", "run_step", "final"]
    assert traces[0]["output_summary"] == "data: Which division x region missed its 2026-Q3 target?"
    assert text_of(events) == answer and len([n for n, _ in events if n == "token"]) > 2   # small chunks
    done = events[-1][1]
    assert done["status"] == "done" and len(done["request_id"]) == 32 and done["unverified_numbers"] == []
    assert set(done) >= {"total_tokens", "total_ms", "report", "unverified_citations"}


def test_doc_only_request_sends_sources_before_the_answer(api):
    api.replies["routing"] = [plan(("doc", "Who must approve a purchase of 7 lakh taka?"))]
    api.doc_answers.append(doc_out("A Director (Procurement Policy, Section 3.1)."))
    events = chat("Who approves 7 lakh?")
    assert kinds(events) == ["trace", "sources", "token", "done"]
    [sources] = [d for n, d in events if n == "sources"]
    assert sources[0]["doc_name"] == "Procurement Policy" and sources[0]["section"] == "3.1"


def test_unverified_numbers_are_listed_in_done(api):
    api.replies["routing"] = [plan(("data", "Q3 target misses"), ("doc", "Approval levels"))]
    api.data_answers.append(data_out("Khulna was 82.01% of target."))
    api.doc_answers.append(doc_out("A Director approves above 5,00,000 (Procurement Policy, Section 3.1)."))
    api.replies["final"] = ["Khulna was 82.01% of target, about 77% of plan (Procurement Policy, Section 9.9)."]
    done = chat("Q3 misses and approval levels?")[-1][1]
    assert done["unverified_numbers"] == ["77%"] and done["unverified_citations"] == ["Procurement Policy, Section 9.9"]


def start_report(api):
    api.replies["routing"] = [plan(("data", "2026-Q3 target attainment by division and region"), report=True)]
    api.data_answers.append(data_out("Building Materials in Khulna was 82.01% of target."))
    api.replies["report"] = [REPORT_MD]
    return chat("Prepare a one-page sales review for management for Q3 2026.")


def test_report_request_pauses_with_an_approval_event(api):
    events = start_report(api)
    assert kinds(events) == ["trace", "approval", "done"]
    assert [t["agent"] for n, t in events if n == "trace"][-1] == "approval"
    approval = events[-2][1]
    assert approval["report_id"] == "rep_000000000001" and approval["preview_md"] == REPORT_MD
    done = events[-1][1]
    assert done["status"] == "awaiting_approval"
    assert done["report"] == {"id": "rep_000000000001", "title": "Q3 2026 sales review", "status": "pending"}


@pytest.mark.parametrize("decision, status", [("approve", "approved"), ("reject", "rejected")])
def test_approve_and_reject_resume_the_graph(api, decision, status):
    start_report(api)
    api.replies["final"] = [f"The Q3 2026 sales review was {status}."]
    response = client.post("/api/approve", json={"session_id": SESSION, "report_id": "rep_000000000001",
                                                 "decision": decision, "note": "checked"})
    events = parse(response.text)
    assert kinds(events) == ["trace", "token", "done"]
    assert [t["agent"] for n, t in events if n == "trace"] == ["approval", "final"]
    assert text_of(events) == f"The Q3 2026 sales review was {status}."
    assert events[-1][1]["report"]["status"] == status
    assert api.decisions == [("rep_000000000001", decision, "checked")]


def test_approving_another_report_id_is_refused(api):
    start_report(api)
    events = parse(client.post("/api/approve", json={"session_id": SESSION, "report_id": "rep_00000000abcd",
                                                     "decision": "approve"}).text)
    assert events[0] == ("error", {"message": "That report is not the one waiting for approval in this session.",
                                   "code": "awaiting_approval"})
    assert api.decisions == []


def test_new_message_while_a_report_waits_gets_a_clear_error(api):
    start_report(api)
    events = chat("And what about Dhaka?")
    assert kinds(events) == ["error", "approval", "done"]
    assert events[0][1] == {"message": "A report is waiting for approval. Approve or reject it first.",
                            "code": "awaiting_approval"}


# ----------------------------------------------------------------------------- guardrails

@pytest.mark.parametrize("body, field", [
    ({"session_id": SESSION, "message": "x" * 1001}, "message"),
    ({"session_id": SESSION, "message": "   "}, "message"),
    ({"session_id": "bad id!", "message": "hi"}, "session_id"),
    ({"session_id": "short", "message": "hi"}, "session_id"),
    ({"message": "hi"}, "session_id"),
])
def test_chat_validation_errors(api, body, field):
    response = client.post("/api/chat", json=body)
    assert response.status_code == 422 and response.json()["error"].startswith(f"Invalid {field}:")


@pytest.mark.parametrize("change, field", [({"decision": "maybe"}, "decision"),
                                           ({"report_id": "rep_1"}, "report_id"),
                                           ({"note": "x" * 501}, "note")])
def test_approve_validation_errors(api, change, field):
    body = {"session_id": SESSION, "report_id": "rep_000000000001", "decision": "approve", **change}
    response = client.post("/api/approve", json=body)
    assert response.status_code == 422 and response.json()["error"].startswith(f"Invalid {field}:")


def test_rate_limit_returns_429_with_a_friendly_message(api):
    api.limit_message = "You have sent 20 requests in the last 10 minutes. Please wait a few minutes and try again."
    response = client.post("/api/chat", json={"session_id": SESSION, "message": "hi"})
    assert response.status_code == 429 and response.json() == {"error": api.limit_message}
    response = client.post("/api/approve", json={"session_id": SESSION, "report_id": "rep_000000000001",
                                                 "decision": "approve"})
    assert response.status_code == 429


def test_client_ip_comes_from_x_forwarded_for(api, monkeypatch):
    seen = []
    monkeypatch.setattr(ratelimit, "check_and_count", lambda ip: seen.append(ip) or "limited")
    client.post("/api/chat", json={"session_id": SESSION, "message": "hi"},
                headers={"X-Forwarded-For": "203.0.113.7, 10.0.0.1"})
    assert seen == ["203.0.113.7"]


def test_heartbeat_while_the_work_is_slow(api, monkeypatch):
    monkeypatch.setattr(config, "SSE_HEARTBEAT_S", 0.05)
    api.replies["routing"] = [plan(("data", "A slow question"))]
    slow = data_out("Done.")
    real_agent = graph.run_data_agent

    def slow_agent(*args, **kwargs):
        time.sleep(0.3)
        return real_agent(*args, **kwargs)

    api.data_answers.append(slow)
    monkeypatch.setattr(graph, "run_data_agent", slow_agent)
    events = chat("slow please")
    assert ("heartbeat", None) in events and events[-1][0] == "done"


def test_every_llm_failing_gives_a_friendly_error_event(api):
    from app.llm import LLMUnavailableError
    api.replies["routing"] = [plan(("data", "Q3 target misses")),             # the plan, then the replan fails
                              LLMUnavailableError("All models failed: openai/gpt-oss-20b: 429")]
    api.data_answers.append(data_out("Sorry, the AI service is busy or unavailable right now.", results={},
                                     error="All models failed: openai/gpt-oss-120b: RateLimitError: 429"))
    events = chat("Which region missed its target?")
    assert kinds(events) == ["trace", "error", "done"]
    assert events[-2][1]["code"] == "llm_unavailable" and "busy" in events[-2][1]["message"]
    assert "RateLimitError" not in json.dumps(events)


def test_planner_llm_failure_is_the_same_friendly_error(api):
    from app.llm import LLMUnavailableError
    api.replies["routing"] = [LLMUnavailableError("All models failed: openai/gpt-oss-20b: 429")]
    events = chat("hello")
    assert [n for n, _ in events][-2:] == ["error", "done"] and events[-2][1]["code"] == "llm_unavailable"


def test_unexpected_errors_never_leak_a_stack_trace(api, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(graph, "run_turn", boom)
    events = chat("hi")
    assert [n for n, _ in events] == ["error", "done"]
    assert events[0][1] == {"message": "Something went wrong while answering. Please try again.", "code": "internal"}
    assert "secret" not in json.dumps(events)


def test_request_timeout_gives_a_friendly_error(api, monkeypatch):
    monkeypatch.setattr(config, "REQUEST_TIMEOUT_S", 0.2)
    monkeypatch.setattr(graph, "run_turn", lambda *a, **k: time.sleep(1) or {})
    events = [e for e in chat("hi") if e[0] != "heartbeat"]
    assert [n for n, _ in events] == ["error", "done"] and events[0][1]["code"] == "timeout"


# ----------------------------------------------------------------------------- traces and other endpoints

def test_traces_are_written_with_the_request_id(api):
    api.replies["routing"] = [plan(("doc", "Who approves 7 lakh?"))]
    api.doc_answers.append(doc_out("A Director (Procurement Policy, Section 3.1)."))
    events = chat("Who approves 7 lakh?")
    [rows] = api.saved_traces
    done = events[-1][1]
    assert {r["request_id"] for r in rows} == {done["request_id"]} and {r["session_id"] for r in rows} == {SESSION}
    assert [r["step"] for r in rows] == list(range(1, len(rows) + 1))
    assert [r["agent"] for r in rows] == [d["agent"] for n, d in events if n == "trace"]   # same as streamed
    assert all(len(r["output_summary"] or "") <= config.TRACE_SUMMARY_CHARS for r in rows)


def test_other_endpoints(api, monkeypatch):
    assert client.get("/api/samples").json()["questions"] == config.SAMPLE_QUESTIONS
    assert len(config.SAMPLE_QUESTIONS) == 6
    monkeypatch.setattr(main, "get_report", lambda rid: {"id": rid, "status": "pending"} if rid.endswith("1") else None)
    assert client.get("/api/reports/rep_000000000001").json() == {"id": "rep_000000000001", "status": "pending"}
    assert client.get("/api/reports/rep_000000000002").status_code == 404
    assert client.get("/api/reports/not-a-report").status_code == 422
    monkeypatch.setattr(tracing, "read_traces", lambda rid: [{"step": 1, "agent": "supervisor"}])
    assert client.get("/api/traces", params={"request_id": "a" * 32}).json()["traces"] == [{"step": 1, "agent": "supervisor"}]
    assert client.get("/api/traces", params={"request_id": "x"}).status_code == 422


def test_chunks_rebuild_the_text():
    text = "Building Materials in Khulna reached 82.01% of its 2026-Q3 target.\n\n- next line"
    pieces = chunks(text, 12)
    assert "".join(pieces) == text and all(len(p) <= 24 for p in pieces) and len(pieces) > 3

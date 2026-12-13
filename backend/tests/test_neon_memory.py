"""Neon integration tests for M5: the reports table and the Postgres checkpointer (marked `neon`).

Skipped without DATABASE_URL / DATABASE_URL_DIRECT. No LLM calls: the LLM and the agents are
faked (see test_graph.World); the reports table and the checkpointer are real. Every row and
checkpoint written here is deleted at the end.
"""

import os
import uuid

import pytest

from app import graph
from app.db import connect_neon
from app.memory import open_checkpointer
from app.tools.common import ToolError
from app.tools.reports import decide_report, get_report, save_report_draft
from test_graph import REPORT_MD, World, data_out, plan

pytestmark = [
    pytest.mark.neon,
    pytest.mark.skipif(not (os.environ.get("DATABASE_URL") and os.environ.get("DATABASE_URL_DIRECT")),
                       reason="DATABASE_URL / DATABASE_URL_DIRECT not set"),
]


@pytest.fixture
def session_id():
    sid = f"pytest-{uuid.uuid4().hex[:10]}"
    yield sid
    with connect_neon() as conn:
        conn.execute("DELETE FROM reports WHERE session_id = %s", (sid,))
    with open_checkpointer() as saver:
        saver.delete_thread(sid)


def test_reports_table_round_trip(session_id):
    approved = save_report_draft(session_id, "Test report A", "# Test report A\nBody.")
    rejected = save_report_draft(session_id, "Test report B", "# Test report B\nBody.")
    row = get_report(approved)
    assert row["status"] == "pending" and row["decided_at"] is None and row["session_id"] == session_id

    decided = decide_report(approved, "approve", "fine")
    assert decided["status"] == "approved" and decided["decided_at"] is not None
    assert decide_report(approved, "approve")["status"] == "approved"            # a repeat is harmless
    with pytest.raises(ToolError, match="already approved"):
        decide_report(approved, "reject")

    decide_report(rejected, "reject", "needs Q2")
    row = get_report(rejected)
    assert row["status"] == "rejected" and row["decision_note"] == "needs Q2" and row["decided_at"]
    assert get_report("rep_doesnotexist") is None
    with pytest.raises(ToolError, match="does not exist"):
        decide_report("rep_doesnotexist", "approve")


@pytest.mark.parametrize("decision, status", [("approve", "approved"), ("reject", "rejected")])
def test_checkpointer_resumes_an_interrupted_request_on_a_new_connection(monkeypatch, session_id, decision, status):
    world = World(monkeypatch)
    monkeypatch.setattr(graph, "save_report_draft", save_report_draft)   # the real reports table
    monkeypatch.setattr(graph, "decide_report", decide_report)
    world.replies["routing"] = [plan(("data", "2026-Q3 target attainment by division and region"), report=True)]
    world.data_answers.append(data_out("Building Materials in Khulna was 82.01% of target."))
    world.replies["report"] = [REPORT_MD]

    with open_checkpointer() as saver:                                   # "request 1"
        paused = graph.run_turn(session_id, message="Prepare a Q3 review", checkpointer=saver)
    report_id = paused["report"]["id"]
    assert paused["status"] == "awaiting_approval" and get_report(report_id)["status"] == "pending"

    world.replies["final"] = [f"The Q3 review was {status}: Khulna reached 82.01% of target."]
    with open_checkpointer() as saver:                                   # "request 2": new connection, new graph
        done = graph.run_turn(session_id, resume={"decision": decision, "note": f"{decision} note"}, checkpointer=saver)
        history = graph.BUILDER.compile(checkpointer=saver).get_state(
            {"configurable": {"thread_id": session_id}}).values["history"]
    assert done["status"] == "done" and done["report"]["status"] == status
    row = get_report(report_id)
    assert (row["status"], row["decision_note"]) == (status, f"{decision} note") and row["decided_at"] is not None
    assert [m["role"] for m in history] == ["user", "assistant"]

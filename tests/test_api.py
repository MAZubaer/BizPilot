"""Tests for the M0 smoke-test endpoints. No real LLM calls (Groq is mocked)."""

import json

import pytest
from fastapi.testclient import TestClient

import api.index as api_index
from backend import config

client = TestClient(api_index.app)


def parse_sse(text: str) -> list[dict]:
    """Split a text/event-stream body into [{event, data}] dicts."""
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines())
        events.append({"event": fields["event"], "data": json.loads(fields["data"])})
    return events


def test_sse_test_streams_five_events(monkeypatch):
    monkeypatch.setattr(config, "SSE_TEST_INTERVAL_S", 0)  # don't wait 4 s in tests

    with client.stream("GET", "/api/sse-test") as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        assert "no-transform" in resp.headers["cache-control"]
        body = "".join(resp.iter_text())

    events = parse_sse(body)
    assert [e["event"] for e in events] == ["tick"] * 5
    assert [e["data"]["n"] for e in events] == [1, 2, 3, 4, 5]


def test_health_ok_with_mocked_groq(monkeypatch):
    monkeypatch.setattr(api_index, "ping_groq", lambda: None)

    resp = client.get("/api/health")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["groq_ok"] is True
    assert body["model"] == config.HEALTH_MODEL
    assert isinstance(body["latency_ms"], int)
    assert "error" not in body


def test_health_reports_groq_failure_instead_of_crashing(monkeypatch):
    def failing_ping():
        raise RuntimeError("rate limited (429)")

    monkeypatch.setattr(api_index, "ping_groq", failing_ping)

    resp = client.get("/api/health")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["groq_ok"] is False
    assert "rate limited (429)" in body["error"]


def test_ping_groq_without_key_raises(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GROQ_API_KEY is not set"):
        api_index.ping_groq()

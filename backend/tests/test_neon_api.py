"""Neon integration for M6: traces and the per-IP rate limit. Skipped without DATABASE_URL."""

import os
import uuid

import pytest

from app import config, ratelimit, tracing
from app.db import connect_neon

pytestmark = [
    pytest.mark.neon,
    pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set"),
]


def test_traces_are_written_and_read_back_by_request_id():
    request_id = uuid.uuid4().hex
    tracer = tracing.Tracer("neon-test-session", request_id)
    tracer.add("supervisor", output_summary="data: Which region sells the most Textiles?")
    tracer.add("data", kind="llm", model="openai/gpt-oss-120b", tokens_in=1200, tokens_out=80,
               tokens_cached=512, latency_ms=900, input_summary="groq, attempt 1")
    tracer.add("data", kind="tool", tool="analyse", input_summary={"operation": "rank"}, error="bad metric")
    try:
        assert tracing.write_traces(tracer)
        rows = tracing.read_traces(request_id)
        assert [(r["step"], r["kind"], r["agent"]) for r in rows] == [
            (1, "node", "supervisor"), (2, "llm", "data"), (3, "tool", "data")]
        assert rows[1]["tokens_cached"] == 512 and rows[2]["error"] == "bad metric"
        assert rows[0]["created_at"] is not None
    finally:
        with connect_neon() as conn:
            conn.execute("DELETE FROM traces WHERE request_id = %s", (request_id,))


def test_rate_limit_counts_per_ip_and_refuses_over_the_limit(monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_PER_10MIN", 2)
    ip = f"test-{uuid.uuid4().hex}"                      # a fake address nobody else uses
    try:
        assert ratelimit.check_and_count(ip) is None
        assert ratelimit.check_and_count(ip) is None
        message = ratelimit.check_and_count(ip)
        assert message and "2 requests in the last 10 minutes" in message
        assert ratelimit.check_and_count(f"{ip}-other") is None   # other IPs are counted separately
    finally:
        with connect_neon() as conn:
            conn.execute("DELETE FROM rate_limit_hits WHERE ip_hash = ANY(%s)",
                         ([ratelimit.ip_hash(ip), ratelimit.ip_hash(f"{ip}-other")],))

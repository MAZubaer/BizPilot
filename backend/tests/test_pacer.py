"""Tests for the token pacer (app/pacer.py): the wait rule, the Neon-shared counters and the fallback."""

import os
import uuid

import pytest

from app import config, pacer
from app.db import NeonError, connect_neon


@pytest.fixture
def local(monkeypatch):
    monkeypatch.setattr(pacer, "_window", {})
    monkeypatch.setattr(pacer, "_now", lambda: 1000.0)


def test_wait_rule_uses_the_oldest_entries_first():
    # entries: (seconds until it leaves the minute, tokens)
    assert pacer._wait_for([(5.0, 7000), (40.0, 500)], 400, 8000) == 0.0       # 7,900 fits
    assert pacer._wait_for([(5.0, 7000), (40.0, 900)], 400, 8000) == 5.0       # wait for the first
    assert pacer._wait_for([(5.0, 1000), (40.0, 7000)], 1500, 8000) == 40.0    # both must go
    assert pacer.wait_seconds("groq", "m", 9000) is None                       # never fits
    assert pacer.wait_seconds("gemini", "m", 99_999) == 0.0                    # not paced


def test_neon_failure_falls_back_to_the_in_process_counter(monkeypatch, local):
    monkeypatch.setattr(config, "PACER_SHARED", True)
    monkeypatch.setattr(pacer, "neon_configured", lambda direct=False: True)
    monkeypatch.setattr(pacer, "_neon_down_until", 0.0)
    calls = []

    def broken_connect(direct=False):
        calls.append(1)
        raise NeonError("DATABASE_URL is not reachable.")

    monkeypatch.setattr(pacer, "connect_neon", broken_connect)
    pacer.record("groq", "openai/gpt-oss-120b", 7800)          # Neon fails: kept in-process
    assert pacer.wait_seconds("groq", "openai/gpt-oss-120b", 400) == pytest.approx(60.0)
    assert len(calls) == 1                                    # then Neon is skipped for a while
    assert not pacer.use_neon()


neon = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.mark.neon
@neon
def test_counters_are_shared_through_neon(monkeypatch, local):
    """One 'process' records tokens; another one (empty local window) sees them in Neon."""
    monkeypatch.setattr(config, "PACER_SHARED", True)
    monkeypatch.setattr(pacer, "_neon_down_until", 0.0)
    model = f"pytest-{uuid.uuid4().hex[:8]}"
    try:
        pacer.record("groq", model, 7800)
        pacer._window.clear()                                  # as if in a different process
        wait = pacer.wait_seconds("groq", model, 400)
        assert 50 < wait <= 60                                 # the 7,800 tokens leave in ~60 s
        assert pacer.wait_seconds("groq", model, 150) == 0.0   # a small call still fits
    finally:
        with connect_neon() as conn:
            conn.execute("DELETE FROM llm_token_usage WHERE model = %s", (model,))

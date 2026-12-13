"""Token pacer: keeps each Groq model under its tokens/minute limit (config.PACER_TOKENS_PER_MINUTE).

Before a call, llm.py asks wait_seconds(): how long until this call's estimated tokens fit in the
model's last 60 s of use (0 = now, None = never fits). After a call it calls record().

The counters are shared through Neon (table llm_token_usage), so every process and every Vercel
instance sees the same minute. Ages come from Neon's clock, so instances agree. If Neon is not
configured or fails, an in-process window is used instead (and Neon is skipped for a minute).

Groq does not count cached prompt tokens toward its limits, so only uncached tokens are counted:
record() gets the real uncached count after a call, and before a call uncached_estimate() lowers
the prompt estimate by the cached share recent calls of the same model and role actually got
(conservative: the lowest of the last few, capped; a fresh process expects no cache).
"""

import logging
import math
import threading
import time
from collections import deque

import psycopg

from app import config
from app.db import NeonError, connect_neon, neon_configured

log = logging.getLogger(__name__)

WINDOW_SQL = """
SELECT tokens, extract(epoch FROM now() - created_at)::float AS age_s
FROM llm_token_usage
WHERE provider = %s AND model = %s AND created_at > now() - interval '60 seconds'
ORDER BY created_at
"""
# One round trip: clean up rows older than 2 minutes, then add this call.
RECORD_SQL = """
WITH old AS (DELETE FROM llm_token_usage WHERE created_at < now() - interval '2 minutes')
INSERT INTO llm_token_usage (provider, model, tokens) VALUES (%s, %s, %s)
"""

_window: dict[tuple[str, str], deque] = {}   # in-process fallback: (provider, model) -> (time, tokens)
_window_lock = threading.Lock()
_now, _sleep = time.monotonic, time.sleep    # replaced in tests

_cache_shares: dict[tuple[str, str, str], deque] = {}   # (provider, model, role) -> (time, cached share)

_conn = None                                 # one cached Neon connection per process
_neon_lock = threading.Lock()                # a psycopg connection is used by one thread at a time
_neon_down_until = 0.0


def use_neon() -> bool:
    return config.PACER_SHARED and neon_configured(direct=False) and time.monotonic() >= _neon_down_until


def _neon(sql: str, params: tuple, fetch: bool = False) -> list[dict] | None:
    """Run one statement on the cached connection; on failure drop it and pause Neon use."""
    global _conn, _neon_down_until
    with _neon_lock:
        try:
            if _conn is None or _conn.closed:
                _conn = connect_neon()
            cursor = _conn.execute(sql, params)
            return cursor.fetchall() if fetch else None
        except (NeonError, psycopg.Error) as e:
            log.warning("Token pacer: Neon unavailable (%s); using the in-process counter for %ss",
                        type(e).__name__, config.PACER_NEON_RETRY_S)
            if _conn is not None:
                _conn.close()
            _conn, _neon_down_until = None, time.monotonic() + config.PACER_NEON_RETRY_S
            raise


def _local_entries(provider: str, model: str) -> list[tuple[float, int]]:
    """(seconds until the entry leaves the minute, tokens) from the in-process window."""
    with _window_lock:
        window = _window.setdefault((provider, model), deque())
        now = _now()
        while window and now - window[0][0] >= 60:
            window.popleft()
        return [(when + 60 - now, tokens) for when, tokens in window]


def _wait_for(entries: list[tuple[float, int]], estimate: int, limit: int) -> float:
    """Seconds until enough of the oldest entries leave the minute for `estimate` to fit."""
    used, wait = sum(tokens for _e, tokens in entries), 0.0
    for expires_in, tokens in entries:   # oldest first
        if used + estimate <= limit:
            break
        used -= tokens
        wait = expires_in
    return max(0.0, wait)


def wait_seconds(provider: str, model: str, estimate: int) -> float | None:
    """Seconds to wait before a call of `estimate` tokens fits (0 = now), or None if it never fits."""
    limit = config.PACER_TOKENS_PER_MINUTE.get(provider)
    if not limit:
        return 0.0
    if estimate > limit:
        return None
    entries = None
    if use_neon():
        try:
            entries = [(60 - r["age_s"], r["tokens"]) for r in _neon(WINDOW_SQL, (provider, model), fetch=True)]
        except (NeonError, psycopg.Error):
            entries = None
    if entries is None:
        entries = _local_entries(provider, model)
    return _wait_for(entries, estimate, limit)


def record(provider: str, model: str, tokens: int) -> None:
    """Count a call's tokens (cached prompt tokens excluded by the caller) for the next minute."""
    if provider not in config.PACER_TOKENS_PER_MINUTE or tokens <= 0:
        return
    with _window_lock:
        _window.setdefault((provider, model), deque()).append((_now(), tokens))
    if use_neon():
        try:
            _neon(RECORD_SQL, (provider, model, tokens))
        except (NeonError, psycopg.Error):
            pass   # already logged; the in-process window has it


def note_cache(provider: str, model: str, role: str, tokens_in: int, cached: int) -> None:
    """Remember which share of a call's prompt was cached (in-process: a guess, not a counter)."""
    if provider not in config.PACER_TOKENS_PER_MINUTE or tokens_in <= 0:
        return
    with _window_lock:
        history = _cache_shares.setdefault((provider, model, role), deque(maxlen=config.PACER_CACHE_HISTORY))
        history.append((_now(), min(max(cached / tokens_in, 0.0), 1.0)))


def expected_cache_share(provider: str, model: str, role: str) -> float:
    """The lowest cached share of the recent calls (0 if none), capped at PACER_CACHE_MAX_SHARE."""
    with _window_lock:
        recent = [share for when, share in _cache_shares.get((provider, model, role), ())
                  if _now() - when <= config.PACER_CACHE_MAX_AGE_S]
    return min(min(recent), config.PACER_CACHE_MAX_SHARE) if recent else 0.0


def uncached_estimate(provider: str, model: str, role: str, prompt_tokens: int) -> int:
    """Expected tokens of a call that count toward the limit: uncached prompt + expected output."""
    if provider not in config.PACER_TOKENS_PER_MINUTE:
        return prompt_tokens + config.PACER_OUTPUT_ESTIMATE
    share = expected_cache_share(provider, model, role)
    return math.ceil(prompt_tokens * (1 - share)) + config.PACER_OUTPUT_ESTIMATE


def sleep(seconds: float) -> None:
    _sleep(seconds)

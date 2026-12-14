"""Per-IP rate limit in Neon (PLAN.md 6.8).

At most RATE_LIMIT_PER_10MIN requests per 10 minutes and RATE_LIMIT_PER_DAY per day for one IP
(chat and approve requests). The IP is stored only as a SHA-256 hash. If Neon is unavailable the
request is allowed (fail open, logged): a database hiccup should not lock everyone out.

Other callers count in their own bucket with their own limits: the remote MCP endpoint uses
scope "mcp" (MCP_RATE_LIMIT_*), stored as the hash of "mcp:<ip>", so MCP tool calls never use up
a visitor's chat requests. Same table, no extra column.
"""

import hashlib
import logging

import psycopg
from starlette.requests import Request

from app import config
from app.db import NeonError, connect_neon

log = logging.getLogger(__name__)

COUNT_SQL = """
SELECT count(*) FILTER (WHERE created_at > now() - interval '10 minutes') AS last_10min,
       count(*) AS last_day
FROM rate_limit_hits
WHERE ip_hash = %s AND created_at > now() - interval '1 day'
"""
# One round trip: delete rows older than a day, then count this request.
RECORD_SQL = """
WITH old AS (DELETE FROM rate_limit_hits WHERE created_at < now() - interval '1 day')
INSERT INTO rate_limit_hits (ip_hash) VALUES (%s)
"""


def ip_hash(ip: str, scope: str = "chat") -> str:
    return hashlib.sha256((ip if scope == "chat" else f"{scope}:{ip}").encode()).hexdigest()


def client_ip(request: Request) -> str:
    """Vercel puts the real client IP first in X-Forwarded-For."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def check_and_count(ip: str, scope: str = "chat", per_10min: int | None = None,
                    per_day: int | None = None) -> str | None:
    """None if the request may go ahead (and it is counted); otherwise a friendly message.
    Chat and approve use the defaults; another scope passes its own limits."""
    per_10min = per_10min or config.RATE_LIMIT_PER_10MIN
    per_day = per_day or config.RATE_LIMIT_PER_DAY
    key = ip_hash(ip, scope)
    try:
        with connect_neon() as conn:
            counts = conn.execute(COUNT_SQL, (key,)).fetchone()
            if counts["last_10min"] >= per_10min:
                return (f"You have sent {per_10min} requests in the last 10 minutes. "
                        "Please wait a few minutes and try again.")
            if counts["last_day"] >= per_day:
                return (f"You have reached today's limit of {per_day} requests. "
                        "Please come back tomorrow.")
            conn.execute(RECORD_SQL, (key,))
    except (NeonError, psycopg.Error) as e:
        log.warning("Rate limit check skipped, Neon unavailable: %s", type(e).__name__)
    return None

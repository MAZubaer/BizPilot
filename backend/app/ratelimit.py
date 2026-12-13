"""Per-IP rate limit in Neon (PLAN.md 6.8).

At most RATE_LIMIT_PER_10MIN requests per 10 minutes and RATE_LIMIT_PER_DAY per day for one IP
(chat and approve requests). The IP is stored only as a SHA-256 hash. If Neon is unavailable the
request is allowed (fail open, logged): a database hiccup should not lock everyone out.
"""

import hashlib
import logging

import psycopg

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


def ip_hash(ip: str) -> str:
    return hashlib.sha256(ip.encode()).hexdigest()


def check_and_count(ip: str) -> str | None:
    """None if the request may go ahead (and it is counted); otherwise a friendly message."""
    key = ip_hash(ip)
    try:
        with connect_neon() as conn:
            counts = conn.execute(COUNT_SQL, (key,)).fetchone()
            if counts["last_10min"] >= config.RATE_LIMIT_PER_10MIN:
                return (f"You have sent {config.RATE_LIMIT_PER_10MIN} requests in the last 10 minutes. "
                        "Please wait a few minutes and try again.")
            if counts["last_day"] >= config.RATE_LIMIT_PER_DAY:
                return (f"You have reached today's limit of {config.RATE_LIMIT_PER_DAY} requests. "
                        "Please come back tomorrow.")
            conn.execute(RECORD_SQL, (key,))
    except (NeonError, psycopg.Error) as e:
        log.warning("Rate limit check skipped, Neon unavailable: %s", type(e).__name__)
    return None

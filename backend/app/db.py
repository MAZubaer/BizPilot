"""Database connections.

- SQLite (data/nobo.db): always opened read-only, for the data tools.
- Neon Postgres: one short-lived connection per request (no long-lived pool on serverless).
  DATABASE_URL is Neon's pooled URL, which goes through PgBouncer in transaction mode, so
  prepared statements are turned off (prepare_threshold=None). Scripts that change the schema
  use DATABASE_URL_DIRECT (non-pooled).
- Connection strings are secrets: errors are redacted so no part of a URL is ever printed.
"""

import os
import re
import sqlite3
from urllib.parse import unquote, urlsplit

import psycopg
from psycopg.rows import dict_row

from app import config


def connect_sqlite_readonly() -> sqlite3.Connection:
    """Open nobo.db read-only. Any write (INSERT, UPDATE, DROP...) fails at the SQLite level."""
    if not config.DB_PATH.exists():
        raise FileNotFoundError(
            f"{config.DB_PATH} not found. Run `python -m scripts.generate_data` from backend/.")
    conn = sqlite3.connect(f"{config.DB_PATH.as_uri()}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only = ON")  # second lock: refuse writes even if mode=ro were lost
    return conn


class NeonError(RuntimeError):
    """Neon is not configured or failed. The message never contains connection details."""


def neon_configured(direct: bool = False) -> bool:
    return bool(os.environ.get("DATABASE_URL_DIRECT" if direct else "DATABASE_URL"))


def redact(text: str, url: str) -> str:
    """Remove every part of a connection string (and any URL or IP address) from an error text."""
    parts = urlsplit(url)
    secrets = [url, parts.netloc, parts.hostname, parts.username, parts.password,
               parts.path.lstrip("/"), parts.query]
    for secret in sorted({unquote(s) for s in secrets if s} | {s for s in secrets if s}, key=len, reverse=True):
        text = text.replace(secret, "***")
    text = re.sub(r"\b\w+://\S+", "***", text)                   # any other URL
    text = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", "***", text)   # IPv4 addresses
    return re.sub(r"\b[0-9a-f]{0,4}(?::[0-9a-f]{0,4}){2,7}\b", "***", text, flags=re.I)  # IPv6


def connect_neon(direct: bool = False) -> psycopg.Connection:
    """Open one Neon connection: autocommit, dict rows, no prepared statements (PgBouncer-safe).
    Use it as `with connect_neon() as conn:` so it is closed after the request."""
    name = "DATABASE_URL_DIRECT" if direct else "DATABASE_URL"
    url = os.environ.get(name)
    if not url:
        raise NeonError(f"{name} is not set.")
    try:
        return psycopg.connect(url, autocommit=True, row_factory=dict_row, prepare_threshold=None,
                               connect_timeout=config.NEON_CONNECT_TIMEOUT_S)
    except psycopg.Error as e:
        first_line = str(e).strip().splitlines()[0] if str(e).strip() else ""
        raise NeonError(f"Could not connect to Neon ({name}): {type(e).__name__}: "
                        f"{redact(first_line, url)}") from None

"""Database connections.

SQLite (data/nobo.db) is always opened read-only. The Neon Postgres connection is added in M4.
"""

import sqlite3

from app import config


def connect_sqlite_readonly() -> sqlite3.Connection:
    """Open nobo.db read-only. Any write (INSERT, UPDATE, DROP...) fails at the SQLite level."""
    if not config.DB_PATH.exists():
        raise FileNotFoundError(
            f"{config.DB_PATH} not found. Run `python -m scripts.generate_data` from backend/.")
    conn = sqlite3.connect(f"{config.DB_PATH.as_uri()}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only = ON")  # second lock: refuse writes even if mode=ro were lost
    return conn

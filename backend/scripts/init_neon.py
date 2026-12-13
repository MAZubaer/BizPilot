"""Create the Neon schema. Safe to run twice (IF NOT EXISTS everywhere).

Run from backend/:  .venv\\Scripts\\python -m scripts.init_neon
1. scripts/init_neon.sql: the pgvector extension, `documents` (M4), `reports` (M5),
   `llm_token_usage`, `traces` and `rate_limit_hits` (M6).
2. PostgresSaver.setup(): LangGraph's checkpoint tables for conversation memory (M5).
Uses DATABASE_URL_DIRECT (non-pooled), loaded from the repo-root .env. Never prints the URL.
"""

import sys
from pathlib import Path

from dotenv import load_dotenv

from app.db import NeonError, connect_neon
from app.memory import open_checkpointer

SQL_PATH = Path(__file__).with_name("init_neon.sql")
TABLES = ("documents", "reports", "llm_token_usage", "traces", "rate_limit_hits")


def _columns(conn, table: str) -> str:
    rows = conn.execute("SELECT column_name, data_type FROM information_schema.columns "
                        "WHERE table_name = %s ORDER BY ordinal_position", (table,)).fetchall()
    return ", ".join(f"{r['column_name']} ({r['data_type']})" for r in rows)


def main() -> int:
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
    try:
        with connect_neon(direct=True) as conn:
            conn.execute(SQL_PATH.read_text(encoding="utf-8"))  # several statements, no parameters
        with open_checkpointer() as saver:
            saver.setup()
        with connect_neon(direct=True) as conn:
            version = conn.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'").fetchone()
            print(f"pgvector extension: version {version['extversion']}")
            for table in TABLES:
                print(f"{table} table: {_columns(conn, table)}")
            counts = {t: conn.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"]   # fixed names only
                      for t in TABLES}
            checkpoint_tables = [r["table_name"] for r in conn.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name LIKE 'checkpoint%%' ORDER BY table_name")]
    except NeonError as e:
        print(f"ERROR: {e}")
        return 1
    print("rows: " + ", ".join(f"{t} {n}" for t, n in counts.items()))
    print(f"checkpointer tables: {', '.join(checkpoint_tables)}")
    print("Neon schema is ready.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

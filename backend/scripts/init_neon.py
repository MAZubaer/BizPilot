"""Create the Neon schema from scripts/init_neon.sql. Safe to run twice (IF NOT EXISTS everywhere).

Run from backend/:  .venv\\Scripts\\python -m scripts.init_neon
Uses DATABASE_URL_DIRECT (non-pooled), loaded from the repo-root .env. Never prints the URL.
"""

import sys
from pathlib import Path

from dotenv import load_dotenv

from app.db import NeonError, connect_neon

SQL_PATH = Path(__file__).with_name("init_neon.sql")


def main() -> int:
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
    try:
        with connect_neon(direct=True) as conn:
            conn.execute(SQL_PATH.read_text(encoding="utf-8"))  # several statements, no parameters
            version = conn.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'").fetchone()
            columns = conn.execute(
                "SELECT column_name, data_type FROM information_schema.columns "
                "WHERE table_name = 'documents' ORDER BY ordinal_position").fetchall()
            rows = conn.execute("SELECT count(*) AS n FROM documents").fetchone()["n"]
    except NeonError as e:
        print(f"ERROR: {e}")
        return 1
    print(f"pgvector extension: version {version['extversion']}")
    print("documents table:", ", ".join(f"{c['column_name']} ({c['data_type']})" for c in columns))
    print(f"documents rows: {rows}")
    print("Neon schema is ready.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Reports in Neon (PLAN.md 6.6): save a draft, read it, record the approval decision.

save_report_draft() is the report agent's tool: it stores the report with status 'pending'.
The human approval step then calls decide_report() to mark it 'approved' or 'rejected'.
"""

import uuid

import psycopg

from app.db import NeonError, connect_neon
from app.tools.common import ToolError

MAX_TITLE_CHARS = 200
MAX_REPORT_CHARS = 20_000
DECISIONS = {"approve": "approved", "reject": "rejected"}


def save_report_draft(session_id: str, title: str, markdown: str) -> str:
    """Save a draft report with status 'pending' and return its report_id."""
    title, markdown = (title or "").strip(), (markdown or "").strip()
    if not title or not markdown:
        raise ToolError("A report needs a title and some markdown content.")
    if len(title) > MAX_TITLE_CHARS or len(markdown) > MAX_REPORT_CHARS:
        raise ToolError(f"Report too long (title max {MAX_TITLE_CHARS}, body max {MAX_REPORT_CHARS} characters).")
    report_id = f"rep_{uuid.uuid4().hex[:12]}"
    _execute("INSERT INTO reports (id, session_id, title, content_md) VALUES (%s, %s, %s, %s)",
             (report_id, session_id, title, markdown))
    return report_id


def get_report(report_id: str) -> dict | None:
    rows = _execute("SELECT id, session_id, title, content_md, status, decision_note, created_at, decided_at "
                    "FROM reports WHERE id = %s", (report_id,), fetch=True)
    return rows[0] if rows else None


def decide_report(report_id: str, decision: str, note: str | None = None) -> dict:
    """Mark a pending report approved or rejected (once). Returns {id, title, status, decided_at}."""
    if decision not in DECISIONS:
        raise ToolError(f"decision must be one of {sorted(DECISIONS)}.")
    rows = _execute("UPDATE reports SET status = %s, decision_note = %s, decided_at = now() "
                    "WHERE id = %s AND status = 'pending' RETURNING id, title, status, decided_at",
                    (DECISIONS[decision], note, report_id), fetch=True)
    if rows:
        return rows[0]
    existing = get_report(report_id)
    if existing is None:
        raise ToolError(f"Report {report_id} does not exist.")
    if existing["status"] == DECISIONS[decision]:   # same decision again (e.g. a retried resume)
        return {k: existing[k] for k in ("id", "title", "status", "decided_at")}
    raise ToolError(f"Report {report_id} is already {existing['status']}.")


def _execute(sql: str, params: tuple, fetch: bool = False) -> list[dict]:
    try:
        with connect_neon() as conn:
            cur = conn.execute(sql, params)
            return cur.fetchall() if fetch else []
    except NeonError as e:
        raise ToolError(f"Report storage is unavailable: {e}") from None
    except psycopg.Error as e:   # query errors carry no connection details
        raise ToolError(f"Report storage failed: {type(e).__name__}.") from None

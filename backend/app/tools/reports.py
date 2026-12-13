"""save_report_draft tool: store a draft management report (built in M5).

M5 will insert the report into the Neon `reports` table with status 'pending'; the
human approval step then marks it approved or rejected.
"""


def save_report_draft(session_id: str, title: str, markdown: str) -> str:
    """Save a draft report with status 'pending' and return its report_id."""
    raise NotImplementedError(
        "save_report_draft is not built yet: it needs the Neon reports table (milestone M5).")

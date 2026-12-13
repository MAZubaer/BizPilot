"""Agent tools as plain Python functions (PLAN.md 6.2). No LLM calls happen here.

Every tool raises ToolError with a message the agent can read and act on.
"""

from app.tools.analyse import analyse
from app.tools.calculator import calculate
from app.tools.charts import chart_spec
from app.tools.common import ToolError
from app.tools.doc_search import doc_search
from app.tools.reports import save_report_draft
from app.tools.sql_tools import describe_table, list_tables, sql_query

__all__ = ["ToolError", "analyse", "calculate", "chart_spec", "describe_table", "doc_search",
           "list_tables", "save_report_draft", "sql_query"]

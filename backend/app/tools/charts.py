"""chart_spec tool: turn a result table into a Recharts-ready JSON spec (no plotting on the server).

Output shapes (the frontend's ChartCard renders them):
  bar / line: {"type", "title", "xKey", "series": [{"dataKey", "name"}], "data": [...]}
  pie:        {"type", "title", "nameKey", "dataKey", "data": [...]}
"""

from typing import Literal

from app import config
from app.tools.common import ToolError

ChartType = Literal["bar", "line", "pie"]


def chart_spec(data: list[dict], chart_type: ChartType, x_key: str,
               y_keys: str | list[str], title: str = "") -> dict:
    """Build a chart spec after checking the axes exist in the data and the values are numbers."""
    if chart_type not in ("bar", "line", "pie"):
        raise ToolError(f"chart_type must be 'bar', 'line' or 'pie', got '{chart_type}'.")
    if not isinstance(data, list) or not data or not all(isinstance(r, dict) for r in data):
        raise ToolError("data must be a non-empty list of rows (e.g. the 'table' from analyse).")
    if len(data) > config.CHART_MAX_POINTS:
        raise ToolError(f"Too many rows to chart ({len(data)}); aggregate to at most "
                        f"{config.CHART_MAX_POINTS}.")
    y_keys = [y_keys] if isinstance(y_keys, str) else list(y_keys)
    if not y_keys:
        raise ToolError("y_keys must name at least one numeric column.")

    available = list(data[0].keys())
    for key in [x_key, *y_keys]:
        if any(key not in row for row in data):
            raise ToolError(f"Column '{key}' is not in the data. Available columns: {available}.")
    for key in y_keys:
        for row in data:
            value = row[key]
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
                raise ToolError(f"'{key}' must be numeric for the y axis; got {value!r} "
                                f"(row {x_key}={row[x_key]!r}).")

    rows = [{x_key: row[x_key], **{key: row[key] for key in y_keys}} for row in data]
    if chart_type == "pie":
        if len(y_keys) != 1:
            raise ToolError("A pie chart shows exactly one value column; pass one y_key.")
        if any((row[y_keys[0]] or 0) < 0 for row in rows):
            raise ToolError("A pie chart cannot show negative values; use a bar chart.")
        return {"type": "pie", "title": title, "nameKey": x_key, "dataKey": y_keys[0], "data": rows}
    return {"type": chart_type, "title": title, "xKey": x_key,
            "series": [{"dataKey": key, "name": key.replace("_", " ")} for key in y_keys],
            "data": rows}

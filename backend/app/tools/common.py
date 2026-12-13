"""Shared helpers for the tools: the ToolError type and the compact result view for the LLM."""

import json
import math

import pandas as pd

from app import config


class ToolError(ValueError):
    """A problem the agent can fix (bad SQL, unknown column...). The message is shown to the LLM."""


def to_records(df: pd.DataFrame) -> list[dict]:
    """DataFrame -> JSON-safe list of dicts (numpy types become plain numbers, NaN becomes null)."""
    if df.columns.duplicated().any():
        dupes = sorted(set(df.columns[df.columns.duplicated()]))
        raise ToolError(f"Column names must be unique; {dupes} appear twice. Use AS aliases.")
    return json.loads(df.to_json(orient="records"))


def _num(x) -> float | None:
    x = float(x)
    return None if math.isnan(x) else round(x, 2)


def summarise(df: pd.DataFrame) -> dict:
    """Summary stats per column: min/max/mean/sum for numbers, distinct values for text."""
    summary = {}
    for col in df.columns:
        values = df[col].dropna()
        if values.empty:
            summary[col] = {"non_null": 0}
        elif pd.api.types.is_numeric_dtype(values) and not pd.api.types.is_bool_dtype(values):
            summary[col] = {"min": _num(values.min()), "max": _num(values.max()),
                            "mean": _num(values.mean()), "sum": _num(values.sum())}
        else:
            distinct = values.astype(str).unique()
            summary[col] = {"distinct": len(distinct), "examples": list(distinct[:5])}
    return summary


def llm_view(df: pd.DataFrame) -> dict:
    """What the LLM sees: at most LLM_MAX_ROWS rows plus summary stats (keeps prompts small)."""
    shown = df.head(config.LLM_MAX_ROWS)
    return {"rows": to_records(shown), "rows_shown": len(shown), "total_rows": len(df),
            "summary": summarise(df)}

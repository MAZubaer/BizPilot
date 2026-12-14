"""analyse tool: predefined Pandas operations on rows from a guarded SELECT.

The agent sends a structured request, never code:
  {operation, metric, group_by, filters, from_month, to_month, source_sql}
Operations: sum, mean, rank, growth_pct, trend, compare_to_target.
Rows come from `source_sql` (checked by the same guard as sql_query) or, if it is
omitted, from a built-in sales view with month, product, division, region,
units_sold and revenue_bdt.
"""

import math
import re
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field, ValidationError

from app import config
from app.tools.common import ToolError, bdt_text, llm_view, to_records
from app.tools.sql_tools import run_select

SALES_VIEW_SQL = """
SELECT s.month, p.name AS product, d.name AS division, r.name AS region,
       s.units_sold, s.revenue_bdt
FROM sales s
JOIN products p ON p.id = s.product_id
JOIN divisions d ON d.id = p.division_id
JOIN regions r ON r.id = s.region_id
"""
TARGETS_SQL = """
SELECT t.month, d.name AS division, r.name AS region, t.target_revenue_bdt AS target_bdt
FROM targets t
JOIN divisions d ON d.id = t.division_id
JOIN regions r ON r.id = t.region_id
"""
TARGET_KEYS = ["month", "division", "region"]   # targets are set per month, division and region
TARGET_PAIR = ["division", "region"]
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")

Operation = Literal["sum", "mean", "rank", "growth_pct", "trend", "compare_to_target"]


class AnalyseRequest(BaseModel):
    operation: Operation
    metric: str = "revenue_bdt"
    group_by: list[str] = Field(default_factory=list)
    filters: dict[str, str | int | list[str | int]] = Field(default_factory=dict)
    from_month: str | None = None   # 'YYYY-MM', inclusive
    to_month: str | None = None     # 'YYYY-MM', inclusive
    source_sql: str | None = None   # optional SELECT; default is the sales view


def analyse(request: AnalyseRequest | dict) -> dict:
    """Run one predefined analysis. Returns a result table, a short summary and an llm_view."""
    try:
        req = AnalyseRequest.model_validate(request)
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
        raise ToolError(f"Invalid analyse request: {problems}") from None

    df = _load(req.source_sql or SALES_VIEW_SQL)
    _check_columns(df, [req.metric, *req.group_by], numeric=req.metric)
    df = _apply_filters(df, req.filters)
    df, note = _apply_month_range(df, req)

    table, summary = OPERATIONS[req.operation](df, req)
    result = {
        "operation": req.operation,
        "request": req.model_dump(exclude_none=True, exclude={"source_sql"}),
        "columns": list(table.columns),
        "table": to_records(table.head(config.SQL_MAX_ROWS)),
        "row_count": len(table),
        "summary": summary,
        "llm_view": llm_view(table),
    }
    if note:
        result["note"] = note
    return result


# ----------------------------------------------------------------------------- loading & checks

def _load(sql: str) -> pd.DataFrame:
    _sql, df, truncated = run_select(sql, config.ANALYSE_MAX_SOURCE_ROWS)
    if truncated:
        raise ToolError(f"source_sql returned more than {config.ANALYSE_MAX_SOURCE_ROWS} rows. "
                        "Filter or aggregate it first.")
    if df.empty:
        raise ToolError("source_sql returned no rows.")
    return df


def _check_columns(df: pd.DataFrame, columns: list[str], numeric: str | None = None) -> None:
    for col in columns:
        if col not in df.columns:
            raise ToolError(f"Unknown column '{col}'. Available columns: {list(df.columns)}.")
    if numeric and not pd.api.types.is_numeric_dtype(df[numeric]):
        raise ToolError(f"metric '{numeric}' must be a numeric column.")


def _apply_filters(df: pd.DataFrame, filters: dict) -> pd.DataFrame:
    """Keep rows where each column equals one of the given values (case-insensitive)."""
    for col, wanted in filters.items():
        if col == "month":  # periods go through from_month/to_month so every operation sees whole months
            raise ToolError("Do not filter on month; set from_month and to_month ('YYYY-MM') instead.")
        _check_columns(df, [col])
        values = wanted if isinstance(wanted, list) else [wanted]
        mask = df[col].astype(str).str.lower().isin([str(v).lower() for v in values])
        if not mask.any():
            valid = sorted(df[col].astype(str).unique())[:25]
            raise ToolError(f"No rows where {col} is {values}. Valid values: {valid}.")
        df = df[mask]
    return df


def _apply_month_range(df: pd.DataFrame, req: AnalyseRequest) -> tuple[pd.DataFrame, str | None]:
    """Keep from_month..to_month. trend and growth_pct default to the full data period (with a note)."""
    needs_period = req.operation in ("growth_pct", "trend")
    if not (needs_period or req.from_month or req.to_month):
        return df, None
    _check_columns(df, ["month"])
    for name in ("from_month", "to_month"):
        value = getattr(req, name)
        if value is not None and not MONTH_RE.match(value):
            raise ToolError(f"{name} must look like 'YYYY-MM' (e.g. '2026-06'), got '{value}'.")
    first, last = df.month.min(), df.month.max()
    note = None
    if needs_period and not (req.from_month and req.to_month):
        missing = [name for name in ("from_month", "to_month") if not getattr(req, name)]
        req.from_month, req.to_month = req.from_month or first, req.to_month or last
        note = (f"No {' or '.join(missing)} given: used {req.from_month} to {req.to_month} "
                f"(the data covers {first} to {last}).")
    start, end = req.from_month or first, req.to_month or last
    for value in (start, end):
        if not first <= value <= last:
            raise ToolError(f"No data for {value}. Data covers {first} to {last}.")
    if start > end:
        raise ToolError(f"from_month {start} is after to_month {end}.")
    return df[(df.month >= start) & (df.month <= end)], note


def _total(df: pd.DataFrame, group_by: list[str], metric: str, how: str = "sum") -> pd.DataFrame:
    if group_by:
        return df.groupby(group_by, as_index=False)[metric].agg(how)
    return pd.DataFrame({metric: [df[metric].agg(how)]})


def _label(row, group_by: list[str]) -> str:
    return " / ".join(str(row[g]) for g in group_by) if group_by else "total"


def _amount(x: float, metric: str) -> str:
    """Money metrics (..._bdt) in the ready-to-copy BDT forms, other metrics with plain commas."""
    return bdt_text(x) if metric.endswith("_bdt") else f"{x:,.0f}"


# ----------------------------------------------------------------------------- operations

def op_sum(df, req):
    table = _total(df, req.group_by, req.metric).sort_values(req.metric, ascending=False)
    top = table.iloc[0]
    summary = f"Total {req.metric}: {_amount(table[req.metric].sum(), req.metric)}"
    if req.group_by:
        summary += f"; largest: {_label(top, req.group_by)} ({_amount(top[req.metric], req.metric)})"
    return table.reset_index(drop=True), summary + "."


def op_mean(df, req):
    table = _total(df, req.group_by, req.metric, "mean").sort_values(req.metric, ascending=False)
    table[req.metric] = table[req.metric].round(2)
    top = table.iloc[0]
    value = _amount(top[req.metric], req.metric) if req.metric.endswith("_bdt") else f"{top[req.metric]:,.2f}"
    return table.reset_index(drop=True), f"Highest mean {req.metric}: {_label(top, req.group_by)} ({value})."


def op_rank(df, req):
    if not req.group_by:
        raise ToolError("rank needs group_by, e.g. ['region'].")
    table = _total(df, req.group_by, req.metric).sort_values(req.metric, ascending=False)
    table.insert(0, "rank", range(1, len(table) + 1))
    # Every ranked group with its amount ready to copy (up to the LLM_MAX_ROWS rows the model sees).
    shown = table.head(config.LLM_MAX_ROWS)
    ranking = "; ".join(f"{r['rank']}. {_label(r, req.group_by)} ({_amount(r[req.metric], req.metric)})"
                        for _, r in shown.iterrows())
    more = f"; +{len(table) - len(shown)} more" if len(table) > len(shown) else ""
    return table.reset_index(drop=True), f"Ranking by {req.metric}: {ranking}{more}."


def op_growth_pct(df, req):
    """Change from from_month to to_month, per group: (to / from - 1) * 100."""
    start = _total(df[df.month == req.from_month], req.group_by, req.metric)
    end = _total(df[df.month == req.to_month], req.group_by, req.metric)
    if req.group_by:
        table = start.merge(end, on=req.group_by, suffixes=("_from", "_to"))
    else:
        table = pd.DataFrame({f"{req.metric}_from": start[req.metric], f"{req.metric}_to": end[req.metric]})
    table = table.rename(columns={f"{req.metric}_from": "from_value", f"{req.metric}_to": "to_value"})
    table["growth_pct"] = [round((b / a - 1) * 100, 2) if a else None
                           for a, b in zip(table.from_value, table.to_value)]
    table = table.sort_values("growth_pct").reset_index(drop=True)
    low, high = table.iloc[0], table.iloc[-1]
    summary = f"{req.metric} {req.from_month} -> {req.to_month}: "
    if len(table) == 1:
        summary += f"{low.growth_pct:+.2f}%."
    else:
        summary += (f"biggest fall {_label(low, req.group_by)} {low.growth_pct:+.2f}%, "
                    f"biggest rise {_label(high, req.group_by)} {high.growth_pct:+.2f}%.")
    return table, summary


def op_trend(df, req):
    """Monthly series (one column per group, ready for a line chart) plus each series' change."""
    monthly = df.groupby(["month", *req.group_by], as_index=False)[req.metric].sum()
    if req.group_by:
        monthly["series"] = monthly.apply(lambda r: _label(r, req.group_by), axis=1)
        table = monthly.pivot(index="month", columns="series", values=req.metric).reset_index()
        table.columns.name = None
    else:
        table = monthly[["month", req.metric]]
    parts = [_series_summary(str(col), table["month"], table[col], req.metric) for col in table.columns[1:]]
    summary = f"{req.metric} trend {req.from_month} -> {req.to_month}: " + "; ".join(parts) + "."
    return table, summary


def avg_monthly_growth_pct(values) -> float | None:
    """Average monthly growth in % from a log-linear fit (needs 3+ positive months, else None)."""
    s = np.asarray(values, dtype=float)
    if len(s) <= 2 or not (s > 0).all():
        return None
    slope = np.polyfit(np.arange(len(s)), np.log(s), 1)[0]
    return (math.exp(slope) - 1) * 100


def _series_summary(name: str, months: pd.Series, values: pd.Series, metric: str) -> str:
    """Total, first-to-last change, average monthly growth, peak and lowest month of one series.
    A series whose peak is far above its median month is flagged as seasonal: there the log-linear
    'avg %/month' is pulled around by the peak, and first-to-last is the better measure. A seasonal
    series also lists EVERY month that far above the median (e.g. two Eid months), highest first."""
    s = values.to_numpy(dtype=float)
    peak, low = int(s.argmax()), int(s.argmin())
    text = f"{name}: total {_amount(s.sum(), metric)}"
    if s[0]:
        text += f", first-to-last {(s[-1] / s[0] - 1) * 100:+.2f}%"
    growth = avg_monthly_growth_pct(s)
    if growth is not None:
        text += f", avg {growth:+.2f}%/month"
    text += (f", peak {months.iloc[peak]} ({_amount(s[peak], metric)}), "
             f"lowest {months.iloc[low]} ({_amount(s[low], metric)})")
    median = float(np.median(s))
    peak_above_median = (s[peak] / median - 1) * 100 if median > 0 else 0.0
    if peak_above_median > config.TREND_SEASONAL_PEAK_PCT:
        high = [i for i in np.argsort(-s) if s[i] > median * (1 + config.TREND_SEASONAL_PEAK_PCT / 100)]
        text += (f". SEASONAL: peak months (more than {config.TREND_SEASONAL_PEAK_PCT:.0f}% above the median "
                 f"month): {', '.join(str(months.iloc[i]) for i in high)}. The peak is {peak_above_median:.0f}% "
                 "above the median month, so avg %/month is distorted; report the first-to-last change instead")
    return text


def _attainment(table: pd.DataFrame, metric: str) -> pd.DataFrame:
    """Add attainment_pct, gap_bdt, shortfall_pct and met_target, lowest attainment first."""
    ratio = table[metric] / table.target_bdt
    table["attainment_pct"] = (ratio * 100).round(2)
    table["gap_bdt"] = (table[metric] - table.target_bdt).round(0)
    table["shortfall_pct"] = ((1 - ratio) * 100).clip(lower=0).round(2)
    table["met_target"] = table[metric] >= table.target_bdt
    return table.sort_values("attainment_pct").reset_index(drop=True)


def _vs_target(row, keys: list[str], metric: str) -> str:
    status = (f"{row.shortfall_pct:.2f}% short, {bdt_text(-row.gap_bdt)} below target" if not row.met_target
              else "met target")
    return (f"{_label(row, keys)} at {row.attainment_pct:.2f}% of target (revenue {bdt_text(row[metric])}, "
            f"target {bdt_text(row.target_bdt)}; {status})")


def op_compare_to_target(df, req):
    """Actual revenue vs targets, always per division x region (the level where targets are set),
    whatever group_by was asked for. Region totals are added to the summary when grouped by region."""
    if req.metric != "revenue_bdt":
        raise ToolError("compare_to_target only works with metric 'revenue_bdt' (targets are revenue).")
    if "product" in req.filters:
        raise ToolError("compare_to_target compares whole divisions with division targets; "
                        "remove the product filter.")
    _check_columns(df, TARGET_KEYS)

    # Sum sales up to the target grain FIRST, so each target row is matched exactly once.
    actual = df.groupby(TARGET_KEYS, as_index=False)[req.metric].sum()
    targets = _load(TARGETS_SQL)
    merged = actual.merge(targets, on=TARGET_KEYS, how="inner", validate="one_to_one")
    if merged.empty:
        raise ToolError("No targets match these rows (targets exist per month, division and region).")
    sums = [req.metric, "target_bdt"]
    table = _attainment(merged.groupby(TARGET_PAIR, as_index=False)[sums].sum(), req.metric)

    period = f"{req.from_month or df.month.min()} to {req.to_month or df.month.max()}"
    parts = [f"Compared per division and region, where targets are set ({period})."]
    if req.group_by and set(req.group_by) != set(TARGET_PAIR):
        parts.append(f"(Requested group_by {req.group_by} was replaced by division and region.)")
    missed = table[~table.met_target]
    if missed.empty:
        parts.append(f"All {len(table)} pairs met their target.")
    else:  # every pair below 100% first
        parts.append(f"{len(missed)} of {len(table)} pairs below target: "
                     + "; ".join(_vs_target(r, TARGET_PAIR, req.metric) for _, r in missed.iterrows()) + ".")
        if len(missed) < len(table):
            parts.append(f"The other {len(table) - len(missed)} pairs met target.")
    if "region" in req.group_by and "division" not in req.group_by:
        regions = _attainment(table.groupby("region", as_index=False)[sums].sum(), req.metric)
        parts.append("Region totals: " + "; ".join(_vs_target(r, ["region"], req.metric) for _, r in regions.iterrows()) + ".")
    return table, " ".join(parts)


OPERATIONS = {"sum": op_sum, "mean": op_mean, "rank": op_rank, "growth_pct": op_growth_pct,
              "trend": op_trend, "compare_to_target": op_compare_to_target}

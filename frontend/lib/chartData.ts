// Helpers for the hand-built charts (components/charts/). A chart spec from the backend
// (backend/app/tools/charts.py) becomes one plain shape, whatever its type:
//   { title, x: the category / time column, series: the number columns, rows }
// plus: which views fit the data, axis ticks, pie slices and x-axis labels.

import { isPercentKey, labelFor, monthLabel } from "./format";
import type { ChartSpec, Row } from "./types";

export type ChartView = "bar" | "line" | "pie" | "table";
export type Series = { key: string; name: string; color: string };
export type Shape = { title: string; x: string; series: Series[]; rows: Row[] };
export type Slice = { label: string; value: number; color: string };

export const MAX_COLUMNS = 8; // more categories (or several series, or negatives): horizontal bars
export const MAX_SLICES = 8; // more pie slices: the smallest fold into "Other"
const TIME_KEY = /month|date|day|week|quarter|year|period/i;

/** One series is cyan (the app's data colour); several use the fixed series palette, in order. */
export function seriesColor(index: number, count: number): string {
  return count === 1 ? "var(--cyan)" : `var(--series-${(index % 8) + 1})`;
}

export function shapeOf(spec: ChartSpec): Shape {
  const title = spec.title || "Chart";
  const keys = spec.type === "pie" ? [spec.dataKey] : spec.series.map((s) => s.dataKey);
  const series = keys.map((key, i) => ({ key, name: labelFor(key), color: seriesColor(i, keys.length) }));
  return { title, x: spec.type === "pie" ? spec.nameKey : spec.xKey, series, rows: spec.data };
}

/** CSV / table columns: the category column, then the value columns. */
export function columnsOf(spec: ChartSpec): string[] {
  const shape = shapeOf(spec);
  return [shape.x, ...shape.series.map((s) => s.key)];
}

/** A finite number, or null (missing values are gaps, never zeros). */
export function num(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/** The 3D columns need one series, at most MAX_COLUMNS categories and no negative values. */
export function fitsColumns(shape: Shape): boolean {
  const key = shape.series[0]?.key;
  return (
    shape.series.length === 1 &&
    shape.rows.length <= MAX_COLUMNS &&
    shape.rows.every((r) => (num(r[key]) ?? 0) >= 0)
  );
}

/**
 * Views that make sense for this data, in a fixed order. Bars always; a line only for a line spec
 * or a time axis; a donut only for one series of parts of a whole (no negatives, no percentages,
 * no time axis, few slices); the table always.
 */
export function viewsFor(spec: ChartSpec): ChartView[] {
  const shape = shapeOf(spec);
  const timeAxis = TIME_KEY.test(shape.x);
  const views: ChartView[] = ["bar"];
  if (spec.type === "line" || timeAxis) views.push("line");
  const values = shape.rows.map((r) => num(r[shape.series[0].key]));
  const parts =
    shape.series.length === 1 &&
    !isPercentKey(shape.series[0].key) &&
    !timeAxis &&
    shape.rows.length <= MAX_SLICES &&
    values.every((v) => v !== null && v >= 0) &&
    values.some((v) => (v ?? 0) > 0);
  if (spec.type === "pie" || parts) views.push("pie");
  views.push("table");
  return views;
}

/** Pie slices in the data's order; past MAX_SLICES the rest become one "Other" slice. */
export function pieSlices(shape: Shape): Slice[] {
  const key = shape.series[0].key;
  const all = shape.rows.map((r) => ({ label: xText(r[shape.x]), value: Math.max(num(r[key]) ?? 0, 0) }));
  const kept = all.length <= MAX_SLICES ? all : all.slice(0, MAX_SLICES - 1);
  if (all.length > MAX_SLICES) {
    kept.push({ label: "Other", value: all.slice(MAX_SLICES - 1).reduce((sum, s) => sum + s.value, 0) });
  }
  return kept.map((s, i) => ({ ...s, color: `var(--series-${i + 1})` }));
}

/** About `count` round axis steps covering min..max, e.g. 0, 10, 20, 30. */
export function niceTicks(min: number, max: number, count = 4): number[] {
  if (min === max) {
    min = Math.min(0, min);
    max = max === 0 ? 1 : Math.max(0, max);
  }
  const raw = (max - min) / count;
  const power = 10 ** Math.floor(Math.log10(raw));
  const error = raw / power; // 1..10: round to a step of 1, 2, 5 or 10 (the same rule d3 uses)
  const step = power * (error >= 7.07 ? 10 : error >= 3.16 ? 5 : error >= 1.41 ? 2 : 1);
  const ticks: number[] = [];
  for (let v = Math.floor(min / step) * step; v <= Math.ceil(max / step) * step + step / 2; v += step) {
    ticks.push(Number(v.toPrecision(12)));
  }
  return ticks;
}

/** A category for people: "2026-03" -> "Mar 2026" (short: "Mar"); anything else as text. */
export function xText(value: unknown, short = false): string {
  const text = value == null ? "" : String(value);
  if (!/^\d{4}-\d{2}$/.test(text)) return text;
  return short ? monthLabel(text).split(" ")[0] : monthLabel(text);
}

/** True when every x value is a month of the same year (then the axis can say just "Mar"). */
export function oneYear(shape: Shape): boolean {
  const years = new Set(shape.rows.map((r) => String(r[shape.x] ?? "").match(/^(\d{4})-\d{2}$/)?.[1]));
  return years.size === 1 && !years.has(undefined);
}

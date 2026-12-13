"use client";

// Renders a chart event (backend/app/tools/charts.py) with Recharts: bar, line or pie.
// Colours come from the fixed series palette in globals.css (same order every time),
// taka values are shown in lakh / crore, and a table view gives the exact numbers.

import { useId, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from "recharts";
import { formatValue, labelFor } from "@/lib/format";
import type { ChartSpec, Row } from "@/lib/types";
import { TableIcon } from "./Icons";

const SERIES = Array.from({ length: 8 }, (_, i) => `var(--series-${i + 1})`);
const MAX_SLICES = 8; // more pie slices are folded into "Other"
const HEIGHT = 280;
const AXIS_TICK = { fill: "var(--muted)", fontSize: 12 };

type Series = { key: string; name: string };

function seriesOf(spec: ChartSpec): Series[] {
  return spec.type === "pie"
    ? [{ key: spec.dataKey, name: labelFor(spec.dataKey) }]
    : spec.series.map((s) => ({ key: s.dataKey, name: labelFor(s.dataKey) }));
}

/** Tooltip in the app's own colours, with formatted values. */
function ChartTooltip({ active, payload, label }: Partial<TooltipContentProps>) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-border bg-surface px-3 py-2 text-sm shadow-lg">
      {label !== undefined && <div className="mb-1 font-medium text-fg">{String(label)}</div>}
      {payload.map((item) => (
        <div key={String(item.dataKey ?? item.name)} className="flex items-center gap-2 text-fg">
          <span className="h-2.5 w-2.5 rounded-sm" style={{ background: item.color ?? item.payload?.fill }} aria-hidden />
          <span className="text-muted">{item.name}</span>
          <span className="ml-auto font-medium tabular-nums">{formatValue(String(item.dataKey), item.value)}</span>
        </div>
      ))}
    </div>
  );
}

/** Pie data with a fixed colour per slice; slices past MAX_SLICES become one "Other" slice. */
function pieData(spec: Extract<ChartSpec, { type: "pie" }>): Row[] {
  const rows = spec.data.slice(0, MAX_SLICES - 1);
  const rest = spec.data.slice(MAX_SLICES - 1);
  if (rest.length === 1) rows.push(rest[0]);
  else if (rest.length > 1) {
    const other = rest.reduce((sum, r) => sum + (Number(r[spec.dataKey]) || 0), 0);
    rows.push({ [spec.nameKey]: "Other", [spec.dataKey]: other });
  }
  return rows.map((r, i) => ({ ...r, fill: SERIES[i] }));
}

function Plot({ spec }: { spec: ChartSpec }) {
  const style = { width: "100%", height: HEIGHT };
  if (spec.type === "pie") {
    return (
      <PieChart responsive style={style}>
        <Pie
          data={pieData(spec)}
          dataKey={spec.dataKey}
          nameKey={spec.nameKey}
          innerRadius="55%"
          outerRadius="85%"
          stroke="var(--surface)"
          strokeWidth={2}
          isAnimationActive={false}
        />
        <Tooltip content={<ChartTooltip />} />
        <Legend formatter={(value) => <span className="text-sm text-fg">{value}</span>} />
      </PieChart>
    );
  }

  const series = seriesOf(spec);
  const yKey = series[0].key; // all series share one axis (never a dual axis)
  const common = (
    <>
      <CartesianGrid vertical={false} stroke="var(--grid)" />
      <XAxis dataKey={spec.xKey} tick={AXIS_TICK} tickLine={false} axisLine={{ stroke: "var(--border)" }} minTickGap={8} />
      <YAxis
        tick={AXIS_TICK}
        tickLine={false}
        axisLine={false}
        width={64}
        tickFormatter={(v: number) => formatValue(yKey, v, true)}
      />
      <Tooltip content={<ChartTooltip />} cursor={{ fill: "var(--surface-2)", stroke: "var(--border)" }} />
      {series.length > 1 && <Legend formatter={(value) => <span className="text-sm text-fg">{value}</span>} />}
    </>
  );

  if (spec.type === "line") {
    return (
      <LineChart responsive style={style} data={spec.data} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
        {common}
        {series.map((s, i) => (
          <Line
            key={s.key}
            dataKey={s.key}
            name={s.name}
            stroke={SERIES[i % SERIES.length]}
            strokeWidth={2}
            dot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)", fill: SERIES[i % SERIES.length] }}
            activeDot={{ r: 5, strokeWidth: 2, stroke: "var(--surface)" }}
            isAnimationActive={false}
          />
        ))}
      </LineChart>
    );
  }
  return (
    <BarChart responsive style={style} data={spec.data} barGap={2} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
      {common}
      {series.map((s, i) => (
        <Bar
          key={s.key}
          dataKey={s.key}
          name={s.name}
          fill={SERIES[i % SERIES.length]}
          radius={[4, 4, 0, 0]}
          maxBarSize={44}
          isAnimationActive={false}
        />
      ))}
    </BarChart>
  );
}

/** The exact numbers behind the chart (for screen readers, colour-blind users and copying). */
function DataTable({ spec }: { spec: ChartSpec }) {
  const x = spec.type === "pie" ? spec.nameKey : spec.xKey;
  const series = seriesOf(spec);
  return (
    <div className="md">
      <div className="table-wrap" tabIndex={0} role="region" aria-label={`Data for ${spec.title || "chart"}`}>
        <table>
          <thead>
            <tr>
              <th scope="col">{labelFor(x)}</th>
              {series.map((s) => (
                <th key={s.key} scope="col" className="text-right">{s.name}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {spec.data.map((row, i) => (
              <tr key={i}>
                <td>{String(row[x] ?? "")}</td>
                {series.map((s) => (
                  <td key={s.key} className="text-right">{formatValue(s.key, row[s.key])}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function ChartCard({ spec }: { spec: ChartSpec }) {
  const [showTable, setShowTable] = useState(false);
  const tableId = useId();
  const title = spec.title || "Chart";
  return (
    <figure className="rounded-xl border border-border bg-surface p-3 sm:p-4">
      <div className="mb-2 flex items-start justify-between gap-3">
        <figcaption className="text-sm font-semibold text-fg">{title}</figcaption>
        <button
          type="button"
          onClick={() => setShowTable((v) => !v)}
          aria-expanded={showTable}
          aria-controls={tableId}
          className="inline-flex shrink-0 items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-muted hover:bg-surface-2 hover:text-fg"
        >
          <TableIcon className="h-4 w-4" />
          {showTable ? "Hide table" : "Show table"}
        </button>
      </div>
      <Plot spec={spec} />
      <p className="sr-only">{`${spec.type} chart. Use "Show table" for the exact values.`}</p>
      <div id={tableId} hidden={!showTable} className="mt-3">
        {showTable && <DataTable spec={spec} />}
      </div>
    </figure>
  );
}

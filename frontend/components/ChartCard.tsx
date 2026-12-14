"use client";

// A chart from the data agent (backend/app/tools/charts.py), drawn without a chart library:
//   bar  : 3D columns (Bar3D) for up to 8 categories of one series, else horizontal bars (HBars)
//   line : SVG line with a crosshair tooltip (charts/LineChart)
//   pie  : SVG donut (charts/Donut)
//   table: the exact numbers (charts/ChartTable)
// The toolbar switches between the views that fit the data, and exports PNG (the card, without
// its toolbar) or CSV (the data). Taka values are shown in lakh / crore.

import { useRef, useState } from "react";
import { columnsOf, fitsColumns, num, shapeOf, viewsFor, xText, type ChartView } from "@/lib/chartData";
import { downloadCsv, downloadPng } from "@/lib/exportChart";
import { formatValue, isMoneyKey, isPercentKey } from "@/lib/format";
import type { ChartSpec } from "@/lib/types";
import Bar3D from "./Bar3D";
import { ActionButton, ToggleButton } from "./ChartToolbar";
import ChartTable from "./charts/ChartTable";
import Donut from "./charts/Donut";
import HBars from "./charts/HBars";
import LineChart from "./charts/LineChart";

const HINTS: Partial<Record<ChartView, string>> = {
  bar: "hover a column",
  line: "hover or use the arrow keys",
  pie: "hover a slice",
};

export default function ChartCard({ spec }: { spec: ChartSpec }) {
  const shape = shapeOf(spec);
  const views = viewsFor(spec);
  const [view, setView] = useState<ChartView>(spec.type);
  const cardRef = useRef<HTMLElement>(null);
  const columns = fitsColumns(shape);
  const key = shape.series[0].key;

  const names: Record<ChartView, [string, string]> = {
    bar: columns ? ["3D", "Show as 3D columns"] : ["Bars", "Show as bars"],
    line: ["Line", "Show as a line"],
    pie: ["Donut", "Show as a donut"],
    table: ["Table", "Show as a table"],
  };
  const unit = isMoneyKey(key) ? "BDT" : isPercentKey(key) ? "%" : "";
  const hint = view === "bar" && !columns ? "" : HINTS[view];
  const subtitle = [shape.series.map((s) => s.name).join(", "), unit && !shape.series[0].name.includes(unit) ? unit : "", hint]
    .filter(Boolean)
    .join(" · ");

  return (
    <figure
      ref={cardRef}
      className="anim-rise flex min-w-0 flex-col gap-4 rounded-card border border-border bg-panel p-4 shadow-[var(--depth-card)] sm:p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <figcaption className="min-w-0">
          <span className="block font-display text-base font-semibold">{shape.title}</span>
          <span className="block text-xs text-muted">{subtitle}</span>
        </figcaption>
        <div className="flex flex-wrap gap-1.5" data-export-skip>
          {views.map((v) => (
            <ToggleButton key={v} pressed={view === v} onClick={() => setView(v)} label={names[v][1]}>
              {names[v][0]}
            </ToggleButton>
          ))}
          <ActionButton onClick={() => cardRef.current && void downloadPng(cardRef.current, shape.title)} label={`Export ${shape.title} as PNG`}>
            PNG
          </ActionButton>
          <ActionButton onClick={() => downloadCsv(shape.rows, columnsOf(spec), shape.title)} label={`Export ${shape.title} as CSV`}>
            CSV
          </ActionButton>
        </div>
      </div>

      {view === "bar" && columns && (
        <Bar3D
          label={`${shape.title}, 3D columns`}
          items={shape.rows.map((r) => ({ label: xText(r[shape.x]), value: num(r[key]) ?? 0 }))}
          valueText={(v) => formatValue(key, v, true)}
          detailText={(item, share) =>
            `${item.label} · ${formatValue(key, item.value)}${isPercentKey(key) ? "" : ` · ${share.toFixed(1)}% of total`}`
          }
        />
      )}
      {view === "bar" && !columns && <HBars shape={shape} />}
      {view === "line" && <LineChart shape={shape} />}
      {view === "pie" && <Donut shape={shape} />}
      {view === "table" && <ChartTable shape={shape} share={views.includes("pie")} />}
    </figure>
  );
}

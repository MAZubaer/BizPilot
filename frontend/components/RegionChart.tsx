"use client";

// Home screen: revenue by region for one division (switchable), as 3D columns or a table,
// with PNG and CSV export. Data: /api/kpis revenue_by_region (every division x region).

import { useRef, useState } from "react";
import { downloadCsv, downloadPng } from "@/lib/exportChart";
import { formatCrore, monthLabel } from "@/lib/format";
import type { Kpis } from "@/lib/types";
import Bar3D from "./Bar3D";
import { ActionButton, ToggleButton } from "./ChartToolbar";

type Props = { data: Kpis["revenue_by_region"]; style?: React.CSSProperties };

export default function RegionChart({ data, style }: Props) {
  const divisions = [...new Set(data.rows.map((r) => r.division))];
  const [division, setDivision] = useState(divisions.includes("Textiles") ? "Textiles" : divisions[0]);
  const [view, setView] = useState<"3d" | "table">("3d");
  const cardRef = useRef<HTMLElement>(null);

  const rows = data.rows.filter((r) => r.division === division).sort((a, b) => b.bdt - a.bdt);
  const total = rows.reduce((sum, r) => sum + r.bdt, 0);
  const share = (bdt: number) => (total ? (bdt / total) * 100 : 0);
  const title = `${division} revenue by region`;
  const period = `${monthLabel(data.from_month)} – ${monthLabel(data.to_month)}`;

  function exportCsv() {
    const table = rows.map((r) => ({
      division: r.division, region: r.region, revenue_bdt: r.bdt, revenue_crore: r.crore,
      share_pct: Number(share(r.bdt).toFixed(1)),
    }));
    downloadCsv(table, ["division", "region", "revenue_bdt", "revenue_crore", "share_pct"], title);
  }

  return (
    <section
      ref={cardRef}
      aria-labelledby="region-chart-title"
      className="anim-rise flex min-w-0 flex-[3_1_420px] flex-col gap-4 rounded-card border border-border bg-panel p-4 sm:p-5"
      style={style}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id="region-chart-title" className="text-lg font-semibold">{title}</h2>
          <p className="text-xs text-muted">{period} · BDT crore{view === "3d" ? " · hover a column" : ""}</p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <ToggleButton pressed={view === "3d"} onClick={() => setView("3d")} label="Show as 3D columns">3D</ToggleButton>
          <ToggleButton pressed={view === "table"} onClick={() => setView("table")} label="Show as a table">Table</ToggleButton>
          <ActionButton onClick={() => cardRef.current && void downloadPng(cardRef.current, title)} label={`Export ${title} as PNG`}>PNG</ActionButton>
          <ActionButton onClick={exportCsv} label={`Export ${title} as CSV`}>CSV</ActionButton>
        </div>
      </div>

      <div role="group" aria-label="Division" className="flex flex-wrap gap-1.5">
        {divisions.map((d) => (
          <ToggleButton key={d} pressed={d === division} onClick={() => setDivision(d)}>{d}</ToggleButton>
        ))}
      </div>

      {view === "3d" ? (
        <Bar3D
          key={division} // grow in again when the division changes
          label={`${title}, ${period}, in BDT crore`}
          items={rows.map((r) => ({ label: r.region, value: r.crore }))}
          valueText={(v) => formatCrore(v)}
          detailText={(item, s) => `${item.label} · ${formatCrore(item.value)} crore · ${s.toFixed(1)}% of ${division} revenue`}
        />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-[13px]">
            <caption className="sr-only">{`${title}, ${period}`}</caption>
            <thead>
              <tr className="text-left text-muted">
                <th scope="col" className="border-b border-border p-2 font-medium">Region</th>
                <th scope="col" className="border-b border-border p-2 text-right font-medium">Crore</th>
                <th scope="col" className="border-b border-border p-2 text-right font-medium">Share</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.region} className="hover:bg-row-hover">
                  <th scope="row" className="border-b border-border p-2 text-left font-normal">{r.region}</th>
                  <td className="num border-b border-border p-2 text-right">{formatCrore(r.crore)}</td>
                  <td className="num border-b border-border p-2 text-right">{share(r.bdt).toFixed(1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

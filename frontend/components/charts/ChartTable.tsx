// The exact numbers behind a chart: for screen readers, colour-blind readers and copying.
// Wide tables scroll inside their own box (never the page). `share` adds a "Share" column
// for parts of a whole (the same data a donut shows).

import { num, xText, type Shape } from "@/lib/chartData";
import { formatValue, labelFor } from "@/lib/format";

export default function ChartTable({ shape, share = false }: { shape: Shape; share?: boolean }) {
  const key = shape.series[0].key;
  const total = shape.rows.reduce((sum, r) => sum + Math.max(num(r[key]) ?? 0, 0), 0);
  const cell = "border-b border-border px-3 py-2";

  return (
    <div className="overflow-x-auto rounded-tile border border-border" tabIndex={0} role="region" aria-label={`Data for ${shape.title}`}>
      <table className="w-full border-collapse text-[13px]">
        <caption className="sr-only">{shape.title}</caption>
        <thead>
          <tr className="text-left text-muted">
            <th scope="col" className={`${cell} font-medium`}>{labelFor(shape.x)}</th>
            {shape.series.map((s) => (
              <th key={s.key} scope="col" className={`${cell} text-right font-medium`}>{s.name}</th>
            ))}
            {share && <th scope="col" className={`${cell} text-right font-medium`}>Share</th>}
          </tr>
        </thead>
        <tbody>
          {shape.rows.map((row, i) => (
            <tr key={i} className="transition-colors hover:bg-row-hover">
              <th scope="row" className={`${cell} whitespace-nowrap text-left font-normal text-text-2`}>{xText(row[shape.x])}</th>
              {shape.series.map((s) => (
                <td key={s.key} className={`${cell} num whitespace-nowrap text-right`}>{formatValue(s.key, row[s.key])}</td>
              ))}
              {share && (
                <td className={`${cell} num text-right`}>{total ? `${(((num(row[key]) ?? 0) / total) * 100).toFixed(1)}%` : "–"}</td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

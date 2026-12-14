// Horizontal bars, used instead of the 3D columns for many categories, several series or
// negative values. One row per category and one thin bar per series, all drawn from a shared
// zero line. Each bar has its value written next to it, so nothing needs a hover to be read.

import { num, xText, type Shape } from "@/lib/chartData";
import { formatValue } from "@/lib/format";
import Legend from "./Legend";

export default function HBars({ shape }: { shape: Shape }) {
  const values = shape.rows.flatMap((r) => shape.series.map((s) => num(r[s.key]) ?? 0));
  const min = Math.min(0, ...values);
  const max = Math.max(0, ...values);
  const span = max - min || 1;
  const zero = (-min / span) * 100; // where 0 sits on the track, in %
  const many = shape.series.length > 1;

  return (
    <div className="flex flex-col gap-3">
      {many && <Legend items={shape.series.map((s) => ({ label: s.name, color: s.color }))} />}
      <ul className="flex flex-col gap-2.5" aria-label={shape.title}>
        {shape.rows.map((row, i) => (
          <li key={i} className="grid grid-cols-[minmax(0,6.5rem)_minmax(0,1fr)] items-center gap-3 text-xs sm:grid-cols-[minmax(0,10rem)_minmax(0,1fr)]">
            <span className="truncate text-text-2" title={xText(row[shape.x])}>{xText(row[shape.x])}</span>
            <div className="flex flex-col gap-1">
              {shape.series.map((s) => {
                const v = num(row[s.key]);
                const width = v === null ? 0 : (Math.abs(v) / span) * 100;
                const left = v !== null && v < 0 ? zero - width : zero;
                return (
                  <div key={s.key} className="flex items-center gap-2">
                    <div className="relative h-3.5 min-w-0 flex-1">
                      {min < 0 && <span aria-hidden className="absolute inset-y-[-3px] w-px bg-border-strong" style={{ left: `${zero}%` }} />}
                      <span
                        aria-hidden
                        className="anim-fill absolute inset-y-0 rounded-[3px]"
                        style={{ left: `${left}%`, width: `${width}%`, background: s.color, transformOrigin: v !== null && v < 0 ? "right" : "left" }}
                      />
                    </div>
                    <span className="num w-[4.75rem] shrink-0 text-right text-text">
                      {many && <span className="sr-only">{s.name}: </span>}
                      {formatValue(s.key, v, true)}
                    </span>
                  </div>
                );
              })}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

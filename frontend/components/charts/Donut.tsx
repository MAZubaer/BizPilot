"use client";

// Donut chart in plain SVG. Each slice is a circle stroke cut with stroke-dasharray (pathLength
// 100 = the whole ring), with a small gap between slices. Hovering a slice, or hovering/focusing
// its legend row, pops it outwards and shows its value and share in the middle.
// More than 8 slices: the smallest fold into "Other" (lib/chartData pieSlices).

import { useState } from "react";
import { pieSlices, type Shape } from "@/lib/chartData";
import { formatValue } from "@/lib/format";

const SIZE = 200;
const C = SIZE / 2; // centre
const R = 72; // ring radius (middle of the stroke)
const STROKE = 30;
const POP = 7; // px a slice moves out when active

export default function Donut({ shape }: { shape: Shape }) {
  const [active, setActive] = useState<number | null>(null);
  const key = shape.series[0].key;
  const slices = pieSlices(shape);
  const total = slices.reduce((sum, s) => sum + s.value, 0);
  if (!total) return <p className="text-sm text-muted">No values to chart.</p>;

  const gap = slices.filter((s) => s.value > 0).length > 1 ? 0.8 : 0; // % of the ring
  const share = (v: number) => (v / total) * 100;
  const pcts = slices.map((s) => share(s.value));
  const arcs = slices.map((s, i) => {
    const pct = pcts[i];
    const start = pcts.slice(0, i).reduce((sum, p) => sum + p, 0); // where the slice begins, in %
    const mid = ((start + pct / 2) / 100) * 2 * Math.PI - Math.PI / 2; // angle of the slice's middle
    return { ...s, pct, start, dx: Math.cos(mid) * POP, dy: Math.sin(mid) * POP };
  });
  const current = active === null ? null : arcs[active];

  return (
    <div className="flex flex-wrap items-center gap-6">
      <svg
        width={SIZE}
        height={SIZE}
        viewBox={`0 0 ${SIZE} ${SIZE}`}
        className="anim-pop-badge mx-auto shrink-0 overflow-visible"
        aria-hidden
        onPointerLeave={() => setActive(null)}
      >
        {arcs.map((a, i) =>
          a.pct > 0 ? (
            <g
              key={i}
              style={{
                transform: i === active ? `translate(${a.dx}px, ${a.dy}px)` : undefined,
                transition: "transform 0.25s ease-out",
              }}
            >
              <circle
                cx={C}
                cy={C}
                r={R}
                fill="none"
                stroke={a.color}
                strokeWidth={i === active ? STROKE + 4 : STROKE}
                pathLength={100}
                strokeDasharray={`${Math.max(a.pct - gap, 0.2)} ${100 - Math.max(a.pct - gap, 0.2)}`}
                strokeDashoffset={-a.start}
                transform={`rotate(-90 ${C} ${C})`}
                onPointerEnter={() => setActive(i)}
                style={{
                  transition: "stroke-width 0.25s",
                  filter: i === active ? `drop-shadow(0 0 10px color-mix(in srgb, ${a.color} 50%, transparent))` : undefined,
                }}
              />
            </g>
          ) : null,
        )}
        <text x={C} y={C - 8} textAnchor="middle" fontSize={12} fill="var(--muted)">
          {current ? truncate(current.label, 18) : "Total"}
        </text>
        <text x={C} y={C + 14} textAnchor="middle" fontSize={17} fontWeight={600} fill="var(--text)" style={{ fontFamily: "var(--font-mono)" }}>
          {formatValue(key, current ? current.value : total, true)}
        </text>
        {current && (
          <text x={C} y={C + 32} textAnchor="middle" fontSize={11} fill="var(--muted)" style={{ fontFamily: "var(--font-mono)" }}>
            {current.pct.toFixed(1)}%
          </text>
        )}
      </svg>

      <ul className="flex min-w-[min(100%,15rem)] flex-1 flex-col gap-1" aria-label={shape.title}>
        {arcs.map((a, i) => (
          <li key={i}>
            <button
              type="button"
              onPointerEnter={() => setActive(i)}
              onPointerLeave={() => setActive(null)}
              onFocus={() => setActive(i)}
              onBlur={() => setActive(null)}
              className={`flex min-h-9 w-full items-center pointer-coarse:min-h-11 gap-2.5 rounded-lg px-2 text-left text-[13px] transition-colors ${
                i === active ? "bg-row-hover" : ""
              }`}
            >
              <span aria-hidden className="h-3 w-3 shrink-0 rounded-sm" style={{ background: a.color }} />
              {/* Named by its visible text; screen readers also hear the exact value. */}
              <span className="min-w-0 flex-1 truncate text-text-2">{a.label}</span>
              <span className="sr-only">: </span>
              <span className="num shrink-0 text-text">{formatValue(key, a.value, true)}</span>
              <span className="sr-only">{` (${formatValue(key, a.value)}), `}</span>
              <span className="num w-12 shrink-0 text-right text-muted">{a.pct.toFixed(1)}%</span>
              <span className="sr-only"> of the total</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function truncate(text: string, max: number): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

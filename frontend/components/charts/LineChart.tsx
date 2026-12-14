"use client";

// Line chart in plain SVG: the line draws in with a soft glow, the points pop in, and a crosshair
// with a tooltip follows the pointer (or the arrow keys when the chart has focus). The width is
// measured, so text keeps its real size on phones. All series share one y axis (never two).

import { useEffect, useId, useRef, useState } from "react";
import { niceTicks, num, oneYear, xText, type Shape } from "@/lib/chartData";
import { formatValue } from "@/lib/format";
import Legend from "./Legend";

const HEIGHT = 260;
const PAD = { top: 16, right: 18, bottom: 30, left: 62 };

/** The element's width in px, kept up to date with a ResizeObserver. */
function useWidth(ref: React.RefObject<HTMLElement | null>, initial: number): number {
  const [width, setWidth] = useState(initial);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width) || initial));
    observer.observe(el);
    return () => observer.disconnect();
  }, [ref, initial]);
  return width;
}

export default function LineChart({ shape }: { shape: Shape }) {
  const box = useRef<HTMLDivElement>(null);
  const width = useWidth(box, 640);
  const [active, setActive] = useState<number | null>(null);
  const glowId = `glow-${useId().replace(/[^\w-]/g, "")}`;

  const n = shape.rows.length;
  const values = shape.rows.flatMap((r) => shape.series.map((s) => num(r[s.key]))).filter((v): v is number => v !== null);
  if (!n || !values.length) return <p className="text-sm text-muted">No values to chart.</p>;

  // Start at zero unless every value sits in the top half (then zoom in on the change).
  const low = Math.min(...values);
  const high = Math.max(...values);
  const ticks = niceTicks(low > 0 && low > high / 2 ? low : Math.min(0, low), high);
  const [lo, hi] = [ticks[0], ticks[ticks.length - 1]];
  const plotW = Math.max(width - PAD.left - PAD.right, 40);
  const plotH = HEIGHT - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (n === 1 ? plotW / 2 : (i * plotW) / (n - 1));
  const y = (v: number) => PAD.top + plotH - ((v - lo) / (hi - lo || 1)) * plotH;
  const short = oneYear(shape);
  const labelEvery = Math.max(1, Math.ceil(n / Math.max(1, Math.floor(plotW / 58))));
  const yKey = shape.series[0].key;

  const linePath = (key: string) => {
    let d = "";
    let pen = false; // a missing value lifts the pen (a gap, not a zero)
    shape.rows.forEach((r, i) => {
      const v = num(r[key]);
      if (v === null) {
        pen = false;
        return;
      }
      d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)} `;
      pen = true;
    });
    return d.trim();
  };
  const single = shape.series.length === 1 && shape.rows.every((r) => num(r[yKey]) !== null);
  const base = PAD.top + plotH;

  const describe = (i: number) =>
    `${xText(shape.rows[i][shape.x])}: ${shape.series.map((s) => `${s.name} ${formatValue(s.key, shape.rows[i][s.key])}`).join(", ")}`;

  function pointAt(clientX: number) {
    const rect = box.current?.getBoundingClientRect();
    if (!rect) return;
    const i = n === 1 ? 0 : Math.round(((clientX - rect.left - PAD.left) / plotW) * (n - 1));
    setActive(Math.min(n - 1, Math.max(0, i)));
  }

  function onKey(e: React.KeyboardEvent) {
    const moves: Record<string, (i: number) => number> = {
      ArrowRight: (i) => i + 1, ArrowLeft: (i) => i - 1, Home: () => 0, End: () => n - 1,
    };
    if (!moves[e.key]) return;
    e.preventDefault();
    setActive((i) => Math.min(n - 1, Math.max(0, moves[e.key](i ?? 0))));
  }

  const tipLeft = active === null ? 0 : x(active);
  const tipOnLeft = tipLeft > width / 2;

  return (
    <div className="flex flex-col gap-3">
      {shape.series.length > 1 && <Legend items={shape.series.map((s) => ({ label: s.name, color: s.color }))} />}
      <div
        ref={box}
        className="relative rounded-lg"
        tabIndex={0}
        role="group"
        aria-label={`${shape.title}, line chart. Use the left and right arrow keys to read each point.`}
        onPointerMove={(e) => pointAt(e.clientX)}
        onPointerLeave={() => setActive(null)}
        onFocus={() => setActive((i) => i ?? n - 1)}
        onBlur={() => setActive(null)}
        onKeyDown={onKey}
      >
        <svg width={width} height={HEIGHT} className="block max-w-full" aria-hidden style={{ fontFamily: "var(--font-mono)" }}>
          <defs>
            <linearGradient id={glowId} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor={shape.series[0].color} stopOpacity={0.22} />
              <stop offset="100%" stopColor={shape.series[0].color} stopOpacity={0} />
            </linearGradient>
          </defs>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={PAD.left} x2={PAD.left + plotW} y1={y(t)} y2={y(t)} stroke="var(--grid)" />
              <text x={PAD.left - 10} y={y(t)} dy="0.32em" textAnchor="end" fontSize={11} fill="var(--muted)">
                {formatValue(yKey, t, true)}
              </text>
            </g>
          ))}
          {shape.rows.map((r, i) =>
            i % labelEvery === 0 ? (
              <text key={i} x={x(i)} y={HEIGHT - 8} textAnchor="middle" fontSize={11} fill="var(--muted)">
                {xText(r[shape.x], short)}
              </text>
            ) : null,
          )}
          {single && (
            <path className="anim-rise" d={`${linePath(yKey)} L${x(n - 1)},${base} L${x(0)},${base} Z`} fill={`url(#${glowId})`} />
          )}
          {active !== null && (
            <line x1={x(active)} x2={x(active)} y1={PAD.top} y2={base} stroke="var(--border-strong)" strokeDasharray="4 4" />
          )}
          {shape.series.map((s) => (
            <path
              key={s.key}
              className="anim-draw"
              pathLength={1}
              d={linePath(s.key)}
              fill="none"
              stroke={s.color}
              strokeWidth={2}
              strokeLinejoin="round"
              strokeLinecap="round"
              style={{ filter: `drop-shadow(0 0 6px color-mix(in srgb, ${s.color} 55%, transparent))` }}
            />
          ))}
          {shape.series.map((s) =>
            shape.rows.map((r, i) => {
              const v = num(r[s.key]);
              if (v === null) return null;
              return (
                <circle
                  key={`${s.key}-${i}`}
                  className="anim-pop-badge"
                  cx={x(i)}
                  cy={y(v)}
                  r={i === active ? 6 : 4}
                  fill={s.color}
                  stroke="var(--panel)"
                  strokeWidth={2}
                  style={{ transformBox: "fill-box", transformOrigin: "center", animationDelay: `${300 + i * 40}ms` }}
                />
              );
            }),
          )}
        </svg>

        {active !== null && (
          <div
            className="pointer-events-none absolute top-2 z-10 w-max max-w-[14rem] rounded-lg border border-border bg-raised px-3 py-2 text-xs shadow-[var(--depth-pop)]"
            style={{ left: tipLeft, transform: tipOnLeft ? "translateX(calc(-100% - 12px))" : "translateX(12px)" }}
            aria-hidden
          >
            <p className="mb-1 font-medium text-text">{xText(shape.rows[active][shape.x])}</p>
            {shape.series.map((s) => (
              <p key={s.key} className="flex items-center gap-2 text-text-2">
                <span className="h-2 w-2 rounded-full" style={{ background: s.color }} />
                {shape.series.length > 1 && <span>{s.name}</span>}
                <span className="num ml-auto text-text">{formatValue(s.key, shape.rows[active][s.key])}</span>
              </p>
            ))}
          </div>
        )}
        <p className="sr-only" aria-live="polite">{active !== null ? describe(active) : ""}</p>
      </div>
    </div>
  );
}

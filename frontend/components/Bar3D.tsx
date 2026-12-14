"use client";

// Extruded 3D columns in plain CSS (no chart library): each column is a front face plus a top
// face (skewX) and a side face (skewY), as in the mockup. Columns grow in on first render; hovering
// or focusing one lifts and lights it and shows "Name · value · share" below the chart.
// Each column is a button with a full aria-label, so the chart works with a keyboard and a
// screen reader; callers also offer a Table view. Best for up to ~8 categories.
// Widths use container units (cqw), so the columns fit the card at any screen size.

import { useState } from "react";

export type BarItem = { label: string; value: number };

type Props = {
  items: BarItem[];
  valueText: (value: number) => string; // the number above a column, e.g. "257.63"
  detailText: (item: BarItem, share: number) => string; // the line under the chart and the aria-label
  height?: number; // px for the tallest column
  label: string; // what the chart shows, for screen readers
};

const DEPTH = 14; // px of the top and side faces

export default function Bar3D({ items, valueText, detailText, height = 190, label }: Props) {
  const [active, setActive] = useState(0);
  const max = Math.max(...items.map((i) => i.value), 0);
  const total = items.reduce((sum, i) => sum + Math.max(i.value, 0), 0);
  const share = (v: number) => (total ? (v / total) * 100 : 0);
  const current = items[Math.min(active, items.length - 1)];
  const slot = `calc((100cqw - 32px) / ${Math.max(items.length, 1)})`; // room per category
  const columnWidth = `min(64px, calc(${slot} * 0.62))`;

  if (!items.length || max <= 0) return <p className="text-sm text-muted">No values to chart.</p>;

  return (
    <div className="@container flex flex-col gap-2.5" role="group" aria-label={label}>
      <div
        className="flex items-end justify-around border-b border-border pl-1 pr-5"
        style={{
          height: height + 60,
          backgroundImage: "linear-gradient(var(--grid) 1px, transparent 1px)",
          backgroundSize: "100% 50px",
        }}
      >
        {items.map((item, i) => {
          const on = i === active;
          const h = Math.max(2, Math.round((item.value / max) * height));
          return (
            <button
              key={item.label}
              type="button"
              onPointerEnter={() => setActive(i)}
              onFocus={() => setActive(i)}
              aria-label={detailText(item, share(item.value))}
              data-mark // a chart mark: may be small; the Table view has the same values
              className="group relative shrink-0 rounded-none outline-offset-[6px] transition-transform duration-300 ease-out"
              style={{ width: columnWidth, height: h, transform: on ? "translateY(-8px)" : undefined }}
            >
              <span
                aria-hidden
                className={`num absolute inset-x-[-14px] bottom-full mb-6 text-center text-[11px] sm:text-xs ${on ? "text-text" : "text-muted"}`}
              >
                {valueText(item.value)}
              </span>
              <span aria-hidden className="anim-grow absolute inset-0 block" style={{ "--i": i } as React.CSSProperties}>
                <span
                  className="absolute left-0 w-full origin-bottom-left -skew-x-45 transition-colors duration-300"
                  style={{ top: -DEPTH, height: DEPTH, background: on ? "var(--col-top-on)" : "var(--col-top)" }}
                />
                <span
                  className="absolute left-full top-0 h-full origin-top-left -skew-y-45 transition-colors duration-300"
                  style={{ width: DEPTH, background: on ? "var(--col-side-on)" : "var(--col-side)" }}
                />
                <span
                  className="absolute inset-0 transition-[background,box-shadow] duration-300"
                  style={{
                    background: on ? "var(--col-front-on)" : "var(--col-front)",
                    boxShadow: on ? "0 0 26px var(--cyan-glow)" : "none",
                  }}
                />
              </span>
            </button>
          );
        })}
      </div>
      <div className="flex justify-around pl-1 pr-5" aria-hidden>
        {items.map((item) => (
          <span key={item.label} className="truncate px-0.5 text-center text-xs text-text-2 sm:text-[13px]" style={{ width: slot }}>
            {item.label}
          </span>
        ))}
      </div>
      <p className="num min-h-5 text-xs text-cyan" aria-hidden>
        {current && detailText(current, share(current.value))}
      </p>
    </div>
  );
}

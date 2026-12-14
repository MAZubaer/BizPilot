"use client";

// The four KPI cards on the home screen (data: GET /api/kpis). Numbers count up once, bars fill,
// cards tilt toward the pointer, and clicking a card asks the agents its question.
// Each card is a button whose aria-label holds the final numbers (the count-up is aria-hidden).

import { formatCrore, monthLabel, signedPct } from "@/lib/format";
import { useCountUp, useTilt } from "@/lib/motion";
import type { Kpis } from "@/lib/types";

export const KPI_QUESTIONS = {
  revenue: (current: string, previous: string) => `How did total revenue for ${current} compare with ${previous}?`,
  target: "Which region missed its sales target last quarter, and by how much?",
  growth: (division: string) => `How fast are ${division} sales growing per month?`,
  policy: "Did any purchase orders break the procurement policy?",
};

type CardProps = {
  index: number;
  label: string; // accessible name: the card's full content as one sentence
  tone?: "default" | "warn";
  onAsk: () => void;
  children: React.ReactNode;
};

function Card({ index, label, tone = "default", onAsk, children }: CardProps) {
  const ref = useTilt<HTMLButtonElement>();
  const warn = tone === "warn";
  return (
    <button
      ref={ref}
      type="button"
      onClick={onAsk}
      aria-label={label}
      className={`tilt anim-rise flex min-h-[188px] flex-col gap-2.5 overflow-hidden rounded-card border p-[18px] text-left ${
        warn ? "border-orange-border bg-orange-bg" : "border-border bg-panel"
      }`}
      style={{ "--i": index + 1 } as React.CSSProperties}
    >
      <span aria-hidden className="contents">{children}</span>
    </button>
  );
}

/** A big number that counts up; the final text reserves the width (no layout shift). */
function BigNumber({ value, format, className = "" }: { value: number; format: (n: number) => string; className?: string }) {
  const ref = useCountUp<HTMLSpanElement>(value, format);
  return (
    <span className={`inline-grid font-display text-[32px] font-semibold leading-tight tabular-nums ${className}`}>
      <span className="invisible col-start-1 row-start-1">{format(value)}</span>
      <span ref={ref} className="col-start-1 row-start-1">{format(value)}</span>
    </span>
  );
}

function Bar({ percent, color, glow }: { percent: number; color: string; glow: string }) {
  return (
    <span className="anim-fill block h-1.5 rounded-full" style={{ width: `${Math.min(100, percent)}%`, background: color, boxShadow: `0 0 10px ${glow}` }} />
  );
}

export default function KpiCards({ kpis, onAsk }: { kpis: Kpis; onAsk: (question: string) => void }) {
  const { revenue, target_misses: misses, fastest_growth: growth, policy_breaches: breaches } = kpis;
  const current = revenue.current;
  const previous = revenue.previous;
  const period = `${monthLabel(current.from_month).slice(0, 3)} – ${monthLabel(current.to_month)}`;
  const worst = misses.missed[0];
  const falling = growth.falling_product;
  const fallPeriod = `${monthLabel(falling.from_month).slice(0, 3)} → ${monthLabel(falling.to_month)}`;
  const growthPeriod = `${monthLabel(growth.from_month)} → ${monthLabel(growth.to_month)}`;
  const byRule = Object.fromEntries(breaches.rules.map((r) => [r.rule, r]));
  const approval = byRule["3.1"]?.ids.length ?? 0;
  const quotes = byRule["4.1"]?.ids.length ?? 0;
  const whole = (n: number) => Math.round(n).toLocaleString("en-IN");

  return (
    <div className="relative grid grid-cols-[repeat(auto-fit,minmax(min(230px,100%),1fr))] gap-[18px] [perspective:1000px]">
      <Card
        index={0}
        onAsk={() => onAsk(KPI_QUESTIONS.revenue(period.replace(" – ", "–"), previous.label))}
        label={`Revenue ${period}: ${formatCrore(current.crore)} crore. ${previous.label} full year: ${formatCrore(previous.crore)} crore. Ask how they compare.`}
      >
        <span className="text-xs text-muted">Revenue, {period}</span>
        <span>
          <BigNumber value={current.crore} format={whole} /> <span className="text-base text-muted">crore</span>
        </span>
        <span className="flex flex-col gap-1.5 font-mono text-[11px] text-muted">
          <span className="flex items-center gap-2">
            <span className="w-8">{previous.label}</span>
            <span className="h-1.5 flex-1 rounded-full bg-border-strong" />
          </span>
          <span className="flex items-center gap-2">
            <span className="w-8">{current.to_month.slice(0, 4)}</span>
            <span className="flex-1">
              <Bar percent={(current.bdt / previous.bdt) * 100} color="var(--cyan)" glow="var(--cyan-glow)" />
            </span>
          </span>
        </span>
        <span className="mt-auto text-xs text-muted">{previous.label} full year: {whole(previous.crore)} crore</span>
      </Card>

      {worst ? (
        <Card
          index={1}
          tone="warn"
          onAsk={() => onAsk(KPI_QUESTIONS.target)}
          label={`Target missed in ${misses.quarter.replace("-", " ")}: ${worst.region}, ${worst.division} reached ${worst.attainment_pct}% of target, ${formatCrore(worst.shortfall.crore)} crore short${misses.missed.length > 1 ? `, and ${misses.missed.length - 1} more pairs` : ""}. Ask which region missed its target.`}
        >
          <span className="text-xs text-amber-text">Target missed · {misses.quarter.replace("-", " ")}</span>
          <BigNumber value={worst.attainment_pct} format={(n) => `${n.toFixed(2)}%`} />
          <span className="relative block h-2 rounded-full bg-[color-mix(in_srgb,var(--orange)_18%,transparent)]">
            <span className="absolute inset-y-0 left-0 block" style={{ width: `${Math.min(100, worst.attainment_pct)}%` }}>
              <span className="anim-fill block h-2 rounded-full bg-orange shadow-[0_0_10px_var(--orange-glow)]" />
            </span>
            <span className="absolute -top-1 right-0 h-4 w-0.5 bg-text" title="100% of target" />
          </span>
          <span className="mt-auto text-xs text-orange-text">
            {worst.region} · {worst.division}, {formatCrore(worst.shortfall.crore)} crore short
            {misses.missed.length > 1 && ` (+${misses.missed.length - 1} more)`}
          </span>
        </Card>
      ) : (
        <Card index={1} onAsk={() => onAsk(KPI_QUESTIONS.target)} label={`All ${misses.pairs} division and region pairs met their ${misses.quarter} target.`}>
          <span className="text-xs text-muted">Targets · {misses.quarter.replace("-", " ")}</span>
          <span className="font-display text-[32px] font-semibold">All met</span>
          <span className="mt-auto text-xs text-muted">{misses.pairs} division × region pairs</span>
        </Card>
      )}

      <Card
        index={2}
        onAsk={() => onAsk(KPI_QUESTIONS.growth(growth.division))}
        label={`Fastest growth: ${growth.division}, ${signedPct(growth.monthly_growth_pct)} per month, ${growthPeriod}. ${falling.product} falling: ${signedPct(falling.change_pct)} from ${fallPeriod}. Ask how fast ${growth.division} is growing.`}
      >
        <span className="text-xs text-muted">Fastest growth</span>
        <span>
          <BigNumber value={growth.monthly_growth_pct} format={(n) => signedPct(n)} className="text-cyan" />{" "}
          <span className="text-base text-muted">/ month</span>
        </span>
        <span className="text-xs text-text-2">{growth.division}, {growthPeriod}</span>
        <span className="mt-auto text-xs text-orange-text">
          {falling.product} falling: {signedPct(falling.change_pct)} ({fallPeriod})
        </span>
      </Card>

      <Card
        index={3}
        onAsk={() => onAsk(KPI_QUESTIONS.policy)}
        label={`Policy breaches found: ${breaches.count} purchase orders, ${approval} approval level and ${quotes} quotations. Ask which orders broke the policy.`}
      >
        <span className="text-xs text-muted">Policy breaches found</span>
        <span>
          <BigNumber value={breaches.count} format={(n) => String(Math.round(n))} />{" "}
          <span className="text-base text-muted">purchase orders</span>
        </span>
        <span className="flex flex-wrap gap-1.5">
          {breaches.rules.flatMap((r) =>
            r.ids.map((id) => (
              <span
                key={`${r.rule}-${id}`}
                className="h-[18px] w-[18px] rounded-[5px]"
                style={
                  r.rule === "3.1"
                    ? { background: "var(--orange)", boxShadow: "0 4px 0 var(--orange-key)" }
                    : { background: "var(--amber)", boxShadow: "0 4px 0 var(--amber-key)" }
                }
              />
            )),
          )}
        </span>
        <span className="mt-auto text-xs text-muted">
          {approval} approval level · {quotes} quotations
        </span>
      </Card>
    </div>
  );
}

/** Placeholders with the cards' height while /api/kpis loads (no layout shift). */
export function KpiSkeleton() {
  return (
    <div className="grid grid-cols-[repeat(auto-fit,minmax(min(230px,100%),1fr))] gap-[18px]" aria-hidden>
      {[0, 1, 2, 3].map((i) => (
        <div key={i} className="h-[188px] animate-pulse rounded-card border border-border bg-panel" />
      ))}
    </div>
  );
}

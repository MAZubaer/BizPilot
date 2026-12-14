"use client";

// The home screen ("mission control"), shown while the chat is empty: hero over a perspective grid
// floor, four KPI cards, revenue by region (3D columns) and the agent team, with the question box
// floating at the bottom. All numbers come from GET /api/kpis (computed without an LLM).

import { asOfLabel } from "@/lib/format";
import type { Kpis } from "@/lib/types";
import AgentTeam from "./AgentTeam";
import Composer from "./Composer";
import KpiCards, { KpiSkeleton } from "./KpiCards";
import RegionChart from "./RegionChart";

type Props = {
  kpis: Kpis | null; // null while loading
  kpisFailed: boolean;
  busy: boolean;
  onAsk: (question: string) => void;
  onRetryKpis: () => void;
};

/** Decorative 3D floor behind the hero: a grid plane tilted away, drifting slowly, faded by a mask. */
function GridFloor() {
  return (
    <div
      aria-hidden
      className="pointer-events-none absolute inset-x-0 top-0 h-[460px] overflow-hidden [perspective:420px] [mask-image:linear-gradient(to_bottom,transparent_0%,#000_30%,transparent_100%)]"
    >
      <div
        className="anim-drift absolute -inset-x-[60%] top-[30%] h-[220%] origin-top [transform:rotateX(72deg)]"
        style={{
          backgroundImage:
            "linear-gradient(var(--grid-line) 1px, transparent 1px), linear-gradient(90deg, var(--grid-line) 1px, transparent 1px)",
          backgroundSize: "48px 48px",
        }}
      />
    </div>
  );
}

export default function Home({ kpis, kpisFailed, busy, onAsk, onRetryKpis }: Props) {
  return (
    <div className="relative min-h-0 flex-1 overflow-y-auto overflow-x-hidden">
      <GridFloor />
      <div className="relative mx-auto flex w-full max-w-[1200px] flex-col gap-6 px-4 pb-8 pt-7 sm:px-8">
        <div className="anim-rise">
          <p className="font-mono text-xs tracking-[0.08em] text-cyan">
            {kpis ? `DATA AS OF ${asOfLabel(kpis.as_of_date)}` : " "}
          </p>
          <h1 className="mt-1 text-[32px] font-semibold tracking-[-0.015em] sm:text-[40px]">Mission control</h1>
          <p className="mt-1 text-muted">
            Nobo Industries at a glance. Hover a card to inspect it, click to ask the agents.
          </p>
        </div>

        {kpis ? (
          <>
            <KpiCards kpis={kpis} onAsk={onAsk} />
            <div className="relative flex flex-wrap gap-[18px]">
              <RegionChart data={kpis.revenue_by_region} style={{ "--i": 5 } as React.CSSProperties} />
              <AgentTeam agents={kpis.agents} style={{ "--i": 6 } as React.CSSProperties} />
            </div>
            <p className="text-center text-xs text-dim">Demo project with fictional data. Not affiliated with any company.</p>
          </>
        ) : kpisFailed ? (
          <div role="alert" className="flex flex-wrap items-center gap-3 rounded-card border border-amber-border bg-amber-bg p-4 text-sm text-amber-text">
            The dashboard numbers could not be loaded. You can still ask a question below.
            <button type="button" onClick={onRetryKpis} className="lift rounded-btn border border-amber-border px-3 py-1.5 font-semibold pointer-coarse:min-h-11">
              Try again
            </button>
          </div>
        ) : (
          <>
            <span className="sr-only" role="status">Loading the dashboard…</span>
            <KpiSkeleton />
          </>
        )}
      </div>

      {/* Floats over the bottom of the page; the page keeps room for it below the last card. */}
      <div className="pointer-events-none sticky bottom-0 z-10 px-4 pb-6 pt-4">
        <div className="pointer-events-auto mx-auto w-full max-w-[760px]">
          <Composer variant="floating" busy={busy} onSend={onAsk} />
        </div>
      </div>
    </div>
  );
}

"use client";

// The trace list, grouped by agent: one card per run of the same agent (time, tools, models and
// tokens), the active one highlighted. "N rows" opens every LLM attempt and tool call of the
// group with its badges (failed, fallback, retry, skipped) and errors.

import { useId } from "react";
import { NODE_NAMES, groupInfo, groupsOf, shortModel, type NodeId } from "@/lib/graph";
import { formatMs, formatNumber } from "@/lib/format";
import { agentName, badgesFor, type Badge } from "@/lib/trace";
import type { TraceRow } from "@/lib/types";

const NAME_COLOR: Record<NodeId, string> = {
  supervisor: "text-text",
  doc: "text-violet",
  data: "text-cyan",
  report: "text-amber",
  final: "text-text",
};

const BADGE: Record<Badge["tone"], string> = {
  danger: "border-orange-border bg-orange-bg text-orange-text",
  warn: "border-amber-border bg-amber-bg text-amber-text",
  info: "border-border bg-panel-2 text-muted",
};

const KIND: Record<TraceRow["kind"], string> = { node: "step", llm: "LLM", tool: "tool" };

function Pill({ badge }: { badge: Badge }) {
  return <span className={`rounded-full border px-1.5 font-mono text-[11px] leading-4 ${BADGE[badge.tone]}`}>{badge.label}</span>;
}

function Rows({ rows, badges }: { rows: TraceRow[]; badges: Badge[][] }) {
  return (
    <ol className="mt-2 flex flex-col gap-2 border-l border-border pl-3">
      {rows.map((row, i) => (
        <li key={`${row.step}-${i}`} className="min-w-0">
          <div className="flex items-baseline gap-2 text-xs">
            <span className="num text-dim">#{row.step}</span>
            <span className="text-text-2">{agentName(row.agent)}</span>
            <span className="text-dim">{KIND[row.kind] ?? row.kind}</span>
            <span className="num ml-auto text-muted">{formatMs(row.latency_ms)}</span>
          </div>
          {(row.tool || row.model) && <p className="break-all font-mono text-[11px] text-text-2">{row.tool ?? shortModel(row.model)}</p>}
          {row.kind === "llm" && !row.error && (
            <p className="num text-[11px] text-muted">
              {formatNumber(row.tokens_in + row.tokens_out)} tokens
              {row.tokens_cached > 0 && ` (${formatNumber(row.tokens_cached)} cached)`}
            </p>
          )}
          {row.kind !== "llm" && row.output_summary && (
            <p className="line-clamp-3 text-[11px] text-muted" title={row.output_summary}>
              {row.output_summary}
            </p>
          )}
          {badges[i].length > 0 && (
            <div className="mt-1 flex flex-wrap gap-1">
              {badges[i].map((b) => (
                <Pill key={b.label} badge={b} />
              ))}
            </div>
          )}
          {row.error && (
            <p className="line-clamp-2 text-[11px] text-orange-text" title={row.error}>
              {row.error}
            </p>
          )}
        </li>
      ))}
    </ol>
  );
}

export default function TraceGroups({ rows, active }: { rows: TraceRow[]; active: NodeId | null }) {
  const titleId = useId(); // the panel can be on screen twice (column and drawer)
  const badges = badgesFor(rows);
  const groups = groupsOf(rows);
  const activeIndex = active ? groups.findLastIndex((g) => g.node === active) : -1;

  return (
    <section aria-labelledby={titleId} className="flex flex-col gap-2">
      <h3 id={titleId} className="font-sans text-[11px] font-semibold uppercase tracking-[1.2px] text-dim">
        Trace
      </h3>
      {groups.length === 0 && <p className="text-xs text-muted">No steps yet.</p>}
      <ol aria-label="Trace steps by agent" className="flex flex-col gap-2">
        {groups.map((g, i) => {
          const info = groupInfo(g);
          const on = i === activeIndex;
          const own = badges.slice(g.first, g.end);
          const fellBack = own.some((b) => b.some((x) => x.label === "fallback"));
          return (
            <li
              key={g.first}
              aria-current={on ? "step" : undefined}
              className={`rounded-tile border px-3 py-2.5 transition-all duration-300 ease-out ${on ? "translate-x-1.5 border-cyan bg-cyan-bg shadow-[0_0_22px_var(--cyan-glow-soft)]" : "border-border bg-panel"}`}
            >
              <div className="flex items-baseline justify-between gap-2">
                <span className={`text-[13px] font-semibold ${g.node ? NAME_COLOR[g.node] : "text-text"}`}>
                  {g.node ? NODE_NAMES[g.node] : "Other"}
                </span>
                <span className="flex items-center gap-1.5">
                  {fellBack && <Pill badge={{ label: "fallback", tone: "warn" }} />}
                  {info.errors > 0 && <Pill badge={{ label: info.errors > 1 ? `${info.errors} errors` : "error", tone: "danger" }} />}
                  <span className="num text-[11px] text-muted">{formatMs(info.ms)}</span>
                </span>
              </div>
              {info.detail && <p className="mt-1 line-clamp-2 font-mono text-[11px] text-text-2">{info.detail}</p>}
              {info.models.length > 0 && (
                <p className="mt-0.5 font-mono text-[11px] text-dim">
                  {info.models.join(" → ")} · {formatNumber(info.tokens)} tok
                </p>
              )}
              <details className="mt-1">
                <summary className="cursor-pointer font-mono text-[11px] text-muted hover:text-text pointer-coarse:py-3.5">
                  {g.rows.length} {g.rows.length === 1 ? "row" : "rows"}
                </summary>
                <Rows rows={g.rows} badges={own} />
              </details>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

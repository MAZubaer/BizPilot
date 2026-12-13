"use client";

// The agent trace of one request: every graph node, LLM call and tool call with model, tokens
// and time, plus badges for failed attempts, fallbacks and retries. Live while a request runs;
// "View trace" on a past answer loads its saved rows (GET /api/traces).

import { formatMs, formatNumber } from "@/lib/format";
import { agentName, badgesFor, totals, type Badge } from "@/lib/trace";
import type { ChatMessage, TraceRow } from "@/lib/types";

const KIND_LABEL: Record<TraceRow["kind"], string> = { node: "Step", llm: "LLM", tool: "Tool" };

const BADGE_CLASS: Record<Badge["tone"], string> = {
  danger: "border-danger-border bg-danger-bg text-danger-fg",
  warn: "border-warn-border bg-warn-bg text-warn-fg",
  info: "border-border bg-surface-2 text-muted",
};

export default function TracePanel({ message }: { message?: ChatMessage }) {
  const rows = message?.traces ?? [];
  const badges = badgesFor(rows);
  const sum = totals(rows);
  const done = message?.done;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="border-b border-border px-4 py-3">
        <h2 className="font-semibold text-fg">Agent trace</h2>
        <p className="text-xs text-muted">
          {!message
            ? "Steps appear here while BizPilot works."
            : message.pending
              ? "Live: current request"
              : done
                ? `Request ${done.request_id.slice(0, 8)}`
                : "Last request"}
        </p>
      </div>

      <ol className="min-h-0 flex-1 overflow-y-auto px-3 py-3" aria-label="Trace steps">
        {rows.length === 0 && (
          <li className="px-1 text-sm text-muted">
            {message?.pending ? "Waiting for the first step…" : "No trace rows yet."}
          </li>
        )}
        {rows.map((row, i) => (
          <li key={`${row.step}-${i}`} className="relative border-l-2 border-border pb-3 pl-4 last:pb-0">
            <span
              className={`absolute -left-[5px] top-1.5 h-2 w-2 rounded-full ${row.error ? "bg-danger-fg" : row.kind === "llm" ? "bg-accent-text" : "bg-muted"}`}
              aria-hidden
            />
            <div className="flex items-baseline gap-2">
              <span className="text-xs tabular-nums text-muted">#{row.step}</span>
              <span className="text-sm font-medium text-fg">{agentName(row.agent)}</span>
              <span className="text-xs text-muted">{KIND_LABEL[row.kind] ?? row.kind}</span>
              <span className="ml-auto text-xs tabular-nums text-muted">{formatMs(row.latency_ms)}</span>
            </div>
            {(row.model || row.tool) && (
              <p className="mt-0.5 break-all font-mono text-xs text-fg/80">{row.tool ?? row.model}</p>
            )}
            {row.kind === "llm" && !row.error && (
              <p className="text-xs tabular-nums text-muted">
                {formatNumber(row.tokens_in + row.tokens_out)} tokens
                {row.tokens_cached > 0 && ` (${formatNumber(row.tokens_cached)} cached)`}
              </p>
            )}
            {row.kind !== "llm" && row.output_summary && (
              <p className="mt-0.5 line-clamp-3 text-xs text-muted" title={row.output_summary}>
                {row.output_summary}
              </p>
            )}
            {badges[i].length > 0 && (
              <div className="mt-1 flex flex-wrap gap-1">
                {badges[i].map((b) => (
                  <span key={b.label} className={`rounded border px-1.5 text-[11px] font-semibold ${BADGE_CLASS[b.tone]}`}>
                    {b.label}
                  </span>
                ))}
              </div>
            )}
            {row.error && (
              <p className="mt-0.5 line-clamp-2 text-xs text-danger-fg" title={row.error}>
                {row.error}
              </p>
            )}
          </li>
        ))}
      </ol>

      <dl className="grid grid-cols-2 gap-x-4 gap-y-1 border-t border-border px-4 py-3 text-xs">
        <dt className="text-muted">Total tokens</dt>
        <dd className="text-right font-medium tabular-nums text-fg">{formatNumber(done?.total_tokens ?? sum.tokens)}</dd>
        <dt className="text-muted">Cached tokens</dt>
        <dd className="text-right tabular-nums text-fg">{formatNumber(sum.cached)}</dd>
        <dt className="text-muted">LLM / tool calls</dt>
        <dd className="text-right tabular-nums text-fg">
          {sum.llmCalls} / {sum.toolCalls}
        </dd>
        <dt className="text-muted">Total time</dt>
        <dd className="text-right font-medium tabular-nums text-fg">{done ? formatMs(done.total_ms) : message?.pending ? "running…" : "–"}</dd>
      </dl>
    </div>
  );
}

"use client";

// The right panel of a conversation: the agent run of the selected answer. A status line, the 3D
// agent graph, the trace grouped by agent and the totals. Live while a request streams (the rows
// arrive as SSE trace events); for a finished request, Replay plays its saved rows again
// (GET /api/traces), one agent stage every 1.2 s.

import { formatMs, formatNumber } from "@/lib/format";
import { NODE_NAMES, graphFrom, groupInfo, groupsOf, panelStatus, phaseOf, type PanelStatus } from "@/lib/graph";
import { totals } from "@/lib/trace";
import type { ChatMessage } from "@/lib/types";
import { useReplay } from "@/lib/useReplay";
import { PlayIcon, StopIcon } from "./Icons";
import AgentGraph from "./trace/AgentGraph";
import TraceGroups from "./trace/TraceGroups";

const TONE: Record<PanelStatus["tone"], { text: string; dot: string; pulse?: string }> = {
  live: { text: "text-cyan", dot: "anim-pulse bg-cyan" },
  wait: { text: "text-amber-text", dot: "anim-pulse bg-amber", pulse: "var(--amber-glow)" },
  error: { text: "text-orange-text", dot: "bg-orange" },
  idle: { text: "text-muted", dot: "bg-muted" },
};

export default function TracePanel({ message }: { message?: ChatMessage }) {
  const replay = useReplay(message);
  const playing = replay.view;
  const phase = playing ? "running" : phaseOf(message);
  const rows = playing?.rows ?? message?.traces ?? [];
  const graph = graphFrom(rows, {
    running: phase === "running",
    failed: phase === "failed",
    active: playing ? playing.active : undefined,
  });

  // While replaying, the status line describes the stage on show ("Data agent: sql_query ×3 · step 2 ok").
  let status = panelStatus(phase, rows, message);
  const stage = groupsOf(rows).at(-1);
  if (playing && stage?.node) status = { text: `Replay · ${NODE_NAMES[stage.node]}: ${groupInfo(stage).detail || "working"}`, tone: "live" };
  const tone = TONE[status.tone];

  const requestId = message?.done?.request_id;
  const sub = !message
    ? "no request yet"
    : playing
      ? `replay · request ${requestId?.slice(0, 8)}`
      : message.pending
        ? "live · current request"
        : requestId
          ? `request ${requestId.slice(0, 8)}`
          : "last request";

  const sum = totals(rows);
  const done = playing ? undefined : message?.done;
  const tiles: [string, string][] = [
    ["Total tokens", formatNumber(done?.total_tokens ?? sum.tokens)],
    ["Cached", formatNumber(sum.cached)],
    ["LLM / tool calls", `${sum.llmCalls} / ${sum.toolCalls}`],
    ["Total time", done ? formatMs(done.total_ms) : phase === "running" ? (playing ? "replaying…" : "running…") : "–"],
  ];

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-start justify-between gap-3 border-b border-border px-4 py-3 sm:px-5">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold text-text">Agent run</h2>
          <p className="font-mono text-[11px] text-dim">
            {sub}
            <span className="hidden pointer-fine:motion-safe:inline"> · move the pointer over the graph</span>
          </p>
        </div>
        <button
          type="button"
          onClick={playing ? replay.stop : () => void replay.start()}
          disabled={!playing && !replay.canReplay}
          title={playing ? undefined : "Play this request's steps again"}
          className="lift flex h-9 shrink-0 items-center pointer-coarse:h-11 gap-1.5 rounded-btn border border-cyan-border bg-cyan-bg px-3 text-xs text-cyan-text disabled:pointer-events-none disabled:opacity-50"
        >
          {playing ? <StopIcon className="h-3 w-3" /> : <PlayIcon className="h-3 w-3" />}
          {playing ? "Stop replay" : "Replay"}
        </button>
      </div>

      <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto overflow-x-hidden px-4 py-4 sm:px-5">
        <p
          aria-live={playing ? "polite" : "off"}
          className={`flex items-center gap-2.5 rounded-btn border border-border bg-panel px-3.5 py-3 font-mono text-xs ${tone.text}`}
        >
          <span
            aria-hidden
            className={`h-2 w-2 shrink-0 rounded-full ${tone.dot}`}
            style={tone.pulse ? ({ "--pulse-color": tone.pulse } as React.CSSProperties) : undefined}
          />
          {status.text}
        </p>

        <AgentGraph graph={graph} />
        <TraceGroups rows={rows} active={graph.active} />

        <dl className="grid grid-cols-2 gap-2.5">
          {tiles.map(([label, value]) => (
            <div key={label} className="lift rounded-tile border border-border bg-panel p-3">
              <dt className="text-[11px] text-dim">{label}</dt>
              <dd className="num text-base text-text">{value}</dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  );
}

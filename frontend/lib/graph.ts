// The agent graph of one request, worked out from its trace rows (the same rows the SSE stream
// sends live and GET /api/traces returns later). Pure functions, so every case is easy to test.
//
// What the backend sends (backend/app/graph.py, llm.py, agents/*):
//   - one "llm" row per model attempt (agent = supervisor | doc | data | report | final),
//   - one "tool" row per tool call (doc_search, sql_query, analyse ...),
//   - one "node" row when a graph node finishes: supervisor (summary "doc: …; data: …" = the plan),
//     run_step ("step 2 (data) ok: …" or "… failed: …"), report, save_report, approval, final.

import { formatMs } from "./format";
import { badgesFor, statusLine } from "./trace";
import type { ChatMessage, TraceRow } from "./types";

export type NodeId = "supervisor" | "doc" | "data" | "report" | "final";
export type NodeState = "idle" | "active" | "done" | "skipped" | "error";
export type GraphNode = { id: NodeId; state: NodeState; fallback: string | null };
export type Graph = { nodes: Record<NodeId, GraphNode>; active: NodeId | null };

export const NODE_IDS: NodeId[] = ["supervisor", "doc", "data", "report", "final"];
export const NODE_NAMES: Record<NodeId, string> = {
  supervisor: "Supervisor",
  doc: "Doc agent",
  data: "Data agent",
  report: "Report agent",
  final: "Final answer",
};
export const STATE_TEXT: Record<NodeState, string> = {
  idle: "idle",
  active: "active",
  done: "done",
  skipped: "not used",
  error: "error",
};

/** The graph node a row belongs to. run_step rows name their agent: "step 2 (data) ok: …". */
export function nodeOf(row: TraceRow): NodeId | null {
  switch (row.agent) {
    case "supervisor":
    case "doc":
    case "data":
    case "report":
    case "final":
      return row.agent;
    case "save_report":
    case "approval":
      return "report";
    case "run_step": {
      const m = /^step \d+ \((data|doc)\)/.exec(row.output_summary ?? "");
      return m ? (m[1] as NodeId) : null;
    }
    default:
      return null;
  }
}

/** The steps of the latest plan, in order ("doc: …; data: …" → ["doc", "data"]), or null before planning. */
export function planOf(rows: TraceRow[]): NodeId[] | null {
  const row = rows.findLast((r) => r.agent === "supervisor" && r.kind === "node" && !r.error);
  if (!row) return null;
  return [...(row.output_summary ?? "").matchAll(/(?:^|; )(data|doc): /g)].map((m) => m[1] as NodeId);
}

/** True when a node's latest finished run failed: an error on its node row, or a failed step. */
function failed(own: TraceRow[]): boolean {
  const last = own.findLast((r) => r.kind === "node");
  if (!last) return false;
  return Boolean(last.error) || / failed:/.test(last.output_summary ?? "");
}

/** The node running right now. After a node finishes, the next planned step if it is known, else null. */
export function liveActive(rows: TraceRow[]): NodeId | null {
  const last = rows.findLast((r) => nodeOf(r) !== null);
  if (!last) return "supervisor"; // nothing yet: the supervisor is planning
  if (last.kind !== "node") return nodeOf(last); // an LLM or tool call of that agent
  if (last.error || (last.agent !== "supervisor" && last.agent !== "run_step")) return null;
  const stepsRun = rows.filter((r) => r.agent === "run_step").length;
  return planOf(rows)?.[stepsRun] ?? null;
}

export type GraphOptions = {
  running: boolean; // still streaming, or a replay is playing
  failed?: boolean; // the request ended with an error
  active?: NodeId | null; // replay: the stage being shown (overrides the live guess)
};

export function graphFrom(rows: TraceRow[], { running, failed: stopped = false, active }: GraphOptions): Graph {
  const plan = planOf(rows);
  const badges = badgesFor(rows);
  const finalRan = rows.some((r) => nodeOf(r) === "final");
  const paused = rows.some((r) => r.agent === "approval" && r.output_summary === "paused for approval");

  const nodes = {} as Record<NodeId, GraphNode>;
  for (const id of NODE_IDS) {
    const own = rows.filter((r) => nodeOf(r) === id);
    let state: NodeState;
    if (own.length) state = failed(own) ? "error" : "done";
    else if (id === "final" && paused) state = "idle"; // runs after the approve / reject decision
    else if (!running) state = "skipped";
    else if ((id === "doc" || id === "data") && plan && !plan.includes(id)) state = "skipped";
    else if (id === "report" && finalRan) state = "skipped";
    else state = "idle";

    // The model that answered after a failed attempt (the "fallback" badge from lib/trace).
    const i = rows.findLastIndex((r, k) => nodeOf(r) === id && badges[k].some((b) => b.label === "fallback"));
    nodes[id] = { id, state, fallback: i >= 0 ? shortModel(rows[i].model) : null };
  }

  let current: NodeId | null = null;
  if (running) {
    current = active !== undefined ? active : liveActive(rows);
    if (current) nodes[current].state = "active";
  } else if (stopped) {
    // The request ended with an error: mark the node that was working when it stopped.
    const at = liveActive(rows);
    if (at) nodes[at].state = "error";
  }
  return { nodes, active: current };
}

export type PanelStatus = { text: string; tone: "live" | "wait" | "error" | "idle" };

/** The status line above the graph. */
export function panelStatus(phase: Phase, rows: TraceRow[], message?: ChatMessage): PanelStatus {
  switch (phase) {
    case "empty":
      return { text: "Steps appear here while BizPilot works.", tone: "idle" };
    case "running":
      return { text: statusLine(rows.at(-1)), tone: "live" };
    case "awaiting":
      return { text: "Report ready: waiting for your approval", tone: "wait" };
    case "failed": {
      const at = liveActive(rows);
      return { text: at ? `Stopped at ${NODE_NAMES[at]}` : "Stopped", tone: "error" };
    }
    case "done": {
      const done = message?.done;
      if (!done) return { text: "Finished", tone: "idle" };
      const time = formatMs(done.total_ms);
      if (done.status === "awaiting_approval") return { text: `Paused for approval · ${time}`, tone: "idle" };
      const flagged = done.unverified_numbers.length + done.unverified_citations.length;
      return { text: `Done · ${time} · ${flagged ? `${flagged} not verified` : "all checks passed"}`, tone: "idle" };
    }
  }
}

/** "openai/gpt-oss-120b" → "gpt-oss-120b"; Cloudflare's copy of the same model gets a suffix. */
export function shortModel(model: string | null): string {
  if (!model) return "";
  const name = model.split("/").at(-1) ?? model;
  return model.startsWith("@cf/") ? `${name} (Cloudflare)` : name;
}

// ----------------------------------------------------------------------------- trace list

export type TraceGroup = {
  node: NodeId | null;
  rows: TraceRow[];
  first: number; // index of the group's first row in the request (for badges)
  end: number; // index after its last row
};

/** Consecutive rows of the same agent form one group (a replan shows the supervisor again). */
export function groupsOf(rows: TraceRow[]): TraceGroup[] {
  const groups: TraceGroup[] = [];
  rows.forEach((row, i) => {
    const node = nodeOf(row);
    const last = groups.at(-1);
    if (last && (node === null || node === last.node)) {
      last.rows.push(row);
      last.end = i + 1;
    } else {
      groups.push({ node, rows: [row], first: i, end: i + 1 });
    }
  });
  return groups;
}

/** The numbers and one-line description shown on a group's card. */
export function groupInfo(group: TraceGroup) {
  const { rows } = group;
  const llm = rows.filter((r) => r.kind === "llm");
  const nodeRows = rows.filter((r) => r.kind === "node");
  // A node row's latency covers its LLM and tool calls; without one (still running) add them up.
  const ms = (nodeRows.length ? nodeRows : rows).reduce((sum, r) => sum + r.latency_ms, 0);
  const tokens = llm.reduce((sum, r) => sum + r.tokens_in + r.tokens_out, 0);
  const models = [...new Set(llm.map((r) => shortModel(r.model)).filter(Boolean))];

  const counts = new Map<string, number>();
  for (const r of rows) if (r.kind === "tool") counts.set(r.tool ?? "tool", (counts.get(r.tool ?? "tool") ?? 0) + 1);
  const tools = [...counts].map(([name, n]) => (n > 1 ? `${name} ×${n}` : name));

  const lastNode = nodeRows.at(-1);
  let detail = tools.join(" · ");
  if (group.node === "supervisor") {
    const plan = lastNode && !lastNode.error ? planOf([lastNode]) : null;
    detail = lastNode?.error ? "could not plan" : plan ? (plan.length ? `plan: ${plan.join(" → ")}` : "plan: no steps") : "planning…";
  } else if (lastNode?.agent === "run_step") {
    const step = /^step (\d+) \(\w+\) (ok|failed)/.exec(lastNode.output_summary ?? "");
    if (step) detail = [detail, `step ${step[1]} ${step[2]}`].filter(Boolean).join(" · ");
  } else if (!detail && lastNode?.output_summary) {
    detail = lastNode.output_summary;
  }
  return { ms, tokens, models, detail, errors: rows.filter((r) => r.error && !r.error.startsWith("Paced")).length };
}

// ----------------------------------------------------------------------------- request phase

export type Phase = "empty" | "running" | "awaiting" | "failed" | "done";

export function phaseOf(m?: ChatMessage): Phase {
  if (!m) return "empty";
  if (m.pending) return "running";
  if (m.error && (!m.done || m.done.status === "error")) return "failed";
  if (m.approval?.state === "pending" || m.approval?.state === "running") return "awaiting";
  return "done";
}

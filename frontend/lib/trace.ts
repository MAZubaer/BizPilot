// Helpers for trace rows: the live status line, agent names, badges and totals.

import type { TraceRow } from "./types";

export const AGENT_NAMES: Record<string, string> = {
  supervisor: "Supervisor",
  run_step: "Step",
  data: "Data agent",
  doc: "Doc agent",
  report: "Report agent",
  save_report: "Save report",
  approval: "Approval",
  final: "Final answer",
};

export function agentName(agent: string): string {
  return AGENT_NAMES[agent] ?? agent;
}

/** One line telling the user what is happening, from the latest trace row. */
export function statusLine(row: TraceRow | undefined, resuming = false): string {
  if (!row) return resuming ? "Recording your decision…" : "Supervisor planning…";
  switch (row.agent) {
    case "supervisor":
      return row.kind === "llm" ? "Supervisor planning…" : "Plan ready, running the steps…";
    case "data":
      return row.kind === "tool" ? `Data agent: ${row.tool ?? "tool"}…` : "Data agent: thinking…";
    case "doc":
      return row.kind === "tool" ? "Doc agent: searching policies…" : "Doc agent: reading policies…";
    case "run_step":
      return "Step finished, continuing…";
    case "report":
    case "save_report":
      return "Report agent: writing the report…";
    case "approval":
      return "Recording the decision…";
    case "final":
      return "Checking numbers and writing the answer…";
    default:
      return "Working…";
  }
}

export type Badge = { label: string; tone: "danger" | "warn" | "info" };

/** Badges for each row: a failed LLM attempt, the fallback model that followed it, a retry. */
export function badgesFor(rows: TraceRow[]): Badge[][] {
  let lastLlmFailed = false;
  return rows.map((row) => {
    const badges: Badge[] = [];
    if (row.kind === "llm") {
      if (row.error?.startsWith("Paced")) badges.push({ label: "skipped", tone: "warn" });
      else if (row.error) badges.push({ label: "failed", tone: "danger" });
      else if (lastLlmFailed) badges.push({ label: "fallback", tone: "warn" });
      if (/attempt [2-9]/.test(row.input_summary ?? "")) badges.push({ label: "retry", tone: "info" });
      lastLlmFailed = Boolean(row.error);
    } else if (row.error) {
      badges.push({ label: "error", tone: "danger" });
    }
    return badges;
  });
}

export function totals(rows: TraceRow[]) {
  const llm = rows.filter((r) => r.kind === "llm");
  return {
    tokens: llm.reduce((sum, r) => sum + r.tokens_in + r.tokens_out, 0),
    cached: llm.reduce((sum, r) => sum + r.tokens_cached, 0),
    llmCalls: llm.length,
    toolCalls: rows.filter((r) => r.kind === "tool").length,
    errors: rows.filter((r) => r.error).length,
  };
}

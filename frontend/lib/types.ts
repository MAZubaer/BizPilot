// Shapes of the events streamed by /api/chat and /api/approve (backend/app/streaming.py).

export type TraceRow = {
  step: number;
  kind: "node" | "llm" | "tool";
  agent: string; // supervisor, run_step, data, doc, report, save_report, approval, final
  tool: string | null;
  model: string | null;
  tokens_in: number;
  tokens_out: number;
  tokens_cached: number;
  latency_ms: number;
  input_summary: string | null;
  output_summary: string | null;
  error: string | null;
};

export type Row = Record<string, string | number | null>;

export type ChartSpec =
  | { type: "bar" | "line"; title?: string; xKey: string; series: { dataKey: string; name: string }[]; data: Row[] }
  | { type: "pie"; title?: string; nameKey: string; dataKey: string; data: Row[] };

// cited: the answer cites this section; false = searched but not cited (older saved messages: missing = cited).
export type Source = { doc_name: string; section: string; title?: string; snippet?: string; cited?: boolean };

export type Approval = { report_id: string; title: string; preview_md: string };

export type DoneInfo = {
  request_id: string;
  status: string; // done | awaiting_approval | error
  total_tokens: number;
  total_ms: number;
  unverified_numbers: string[];
  unverified_citations: string[];
  report: { id: string; title: string; status: string } | null;
};

export type ErrorInfo = { message: string; code: string };

export type ChatEvent =
  | { event: "trace"; data: TraceRow }
  | { event: "chart"; data: ChartSpec }
  | { event: "sources"; data: Source[] }
  | { event: "approval"; data: Approval }
  | { event: "token"; data: { text: string } }
  | { event: "error"; data: ErrorInfo }
  | { event: "done"; data: DoneInfo };

export type ApprovalState = "pending" | "running" | "approved" | "rejected";

/** One bubble in the chat. Assistant messages collect everything one request streamed. */
export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  text: string;
  charts: ChartSpec[];
  sources: Source[];
  approval?: Approval & { state: ApprovalState };
  error?: string;
  retry?: string; // the question to send again after an error
  done?: DoneInfo;
  traces: TraceRow[];
  pending: boolean; // still streaming
};

// GET /api/kpis (backend/app/kpis.py): home-screen numbers, computed from the data without an LLM.
export type Money = { bdt: number; crore: number; text: string };

export type Kpis = {
  as_of_date: string; // "2026-11-30"
  data_period: { first_month: string; last_month: string; months: number };
  revenue: Record<"previous" | "current", Money & { label: string; from_month: string; to_month: string }>;
  target_misses: {
    quarter: string; // "2026-Q3"
    months: string[];
    pairs: number;
    missed: { division: string; region: string; attainment_pct: number; revenue: Money; target: Money; shortfall: Money }[];
  };
  fastest_growth: {
    division: string;
    monthly_growth_pct: number;
    from_month: string;
    to_month: string;
    by_division: Record<string, number>;
    falling_product: { product: string; change_pct: number; from_month: string; to_month: string };
  };
  policy_breaches: { count: number; rules: { rule: string; name: string; ids: number[] }[] };
  revenue_by_region: { from_month: string; to_month: string; rows: ({ division: string; region: string } & Money)[] };
  agents: {
    team: { id: string; name: string; role: string; model: string; chain: { provider: string; model: string }[] }[];
    providers: string[];
  };
};

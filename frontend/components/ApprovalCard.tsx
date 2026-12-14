"use client";

// A report waiting for human approval: title, scrollable markdown preview, optional note,
// Approve / Reject. The decision is sent by the parent (POST /api/approve, streamed).

import { useId, useState } from "react";
import type { Approval, ApprovalState } from "@/lib/types";
import { CheckIcon, CloseIcon, DocIcon } from "./Icons";
import Markdown from "./Markdown";

type Props = {
  approval: Approval & { state: ApprovalState };
  disabled: boolean; // another request is running
  onDecide: (reportId: string, decision: "approve" | "reject", note: string) => void;
};

const NOTE_MAX = 500; // same limit as the backend

export default function ApprovalCard({ approval, disabled, onDecide }: Props) {
  const [note, setNote] = useState("");
  const ids = useId();
  const { state } = approval;
  const decided = state === "approved" || state === "rejected";
  const locked = disabled || state !== "pending";

  return (
    <section
      id={`report-${approval.report_id}`} // the command palette's "Open pending report" scrolls here
      tabIndex={-1}
      aria-labelledby={`${ids}-title`}
      className="overflow-hidden rounded-xl border border-border bg-surface"
    >
      <header className="flex items-start gap-3 border-b border-border bg-surface-2 px-4 py-3">
        <DocIcon className="mt-0.5 h-5 w-5 shrink-0 text-accent-text" />
        <div className="min-w-0 flex-1">
          <p className="text-xs font-semibold uppercase tracking-wide text-muted">Report for approval</p>
          <h3 id={`${ids}-title`} className="font-semibold text-fg">{approval.title}</h3>
        </div>
        <StatusPill state={state} />
      </header>

      <div
        className="max-h-80 overflow-y-auto px-4 py-3 text-sm"
        tabIndex={0}
        role="region"
        aria-label={`Preview of ${approval.title}`}
      >
        <Markdown text={approval.preview_md} />
      </div>

      {!decided && (
        <div className="border-t border-border px-4 py-3">
          <label htmlFor={`${ids}-note`} className="text-sm font-medium text-fg">
            Note <span className="font-normal text-muted">(optional)</span>
          </label>
          <textarea
            id={`${ids}-note`}
            value={note}
            onChange={(e) => setNote(e.target.value.slice(0, NOTE_MAX))}
            maxLength={NOTE_MAX}
            rows={2}
            disabled={locked}
            placeholder="e.g. Checked with the sales team"
            className="mt-1 w-full resize-y rounded-lg border border-border bg-surface px-3 py-2 text-sm text-fg placeholder:text-muted disabled:opacity-60"
          />
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={locked}
              onClick={() => onDecide(approval.report_id, "approve", note)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-on-accent hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <CheckIcon className="h-4 w-4" />
              Approve
            </button>
            <button
              type="button"
              disabled={locked}
              onClick={() => onDecide(approval.report_id, "reject", note)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-danger-border bg-surface px-4 py-2 text-sm font-semibold text-danger-fg hover:bg-danger-bg disabled:cursor-not-allowed disabled:opacity-50"
            >
              <CloseIcon className="h-4 w-4" />
              Reject
            </button>
            {state === "running" && (
              <span role="status" className="text-sm text-muted">Sending your decision…</span>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

function StatusPill({ state }: { state: ApprovalState }) {
  const styles: Record<ApprovalState, [string, string]> = {
    pending: ["Awaiting approval", "border-warn-border bg-warn-bg text-warn-fg"],
    running: ["Sending…", "border-border bg-surface text-muted"],
    approved: ["Approved", "border-ok-border bg-ok-bg text-ok-fg"],
    rejected: ["Rejected", "border-danger-border bg-danger-bg text-danger-fg"],
  };
  const [label, cls] = styles[state];
  return (
    <span className={`shrink-0 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${cls}`}>
      {state === "approved" && <CheckIcon className="-mt-0.5 mr-1 inline h-3.5 w-3.5" />}
      {label}
    </span>
  );
}

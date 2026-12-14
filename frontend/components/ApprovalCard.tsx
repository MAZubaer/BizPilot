"use client";

// A report waiting for human approval: status (amber pulsing dot while pending, a ✓ / ✕ badge that
// pops in once decided), report id, title, scrollable markdown preview, optional note, Reject /
// Approve. The card tilts slightly under the pointer (off for touch and reduced motion).
// The decision is sent by the parent (POST /api/approve, streamed).

import { useId, useState } from "react";
import { useTilt } from "@/lib/motion";
import type { Approval, ApprovalState } from "@/lib/types";
import { CheckIcon, CloseIcon } from "./Icons";
import Markdown from "./Markdown";

type Props = {
  approval: Approval & { state: ApprovalState };
  disabled: boolean; // another request is running
  onDecide: (reportId: string, decision: "approve" | "reject", note: string) => void;
};

const NOTE_MAX = 500; // same limit as the backend

const STATUS: Record<ApprovalState, { text: string; color: string; head: string }> = {
  pending: { text: "Awaiting your approval", color: "text-amber-text", head: "bg-amber-bg" },
  running: { text: "Sending your decision…", color: "text-muted", head: "bg-panel-2" },
  approved: { text: "Approved", color: "text-cyan-text", head: "bg-cyan-bg" },
  rejected: { text: "Rejected", color: "text-orange-text", head: "bg-orange-bg" },
};

export default function ApprovalCard({ approval, disabled, onDecide }: Props) {
  const [note, setNote] = useState("");
  const tilt = useTilt<HTMLElement>(3, 6);
  const ids = useId();
  const { state } = approval;
  const decided = state === "approved" || state === "rejected";
  const locked = disabled || state !== "pending";
  const status = STATUS[state];

  return (
    <section
      ref={tilt}
      id={`report-${approval.report_id}`} // the command palette's "Open pending report" scrolls here
      tabIndex={-1}
      aria-labelledby={`${ids}-title`}
      className={`tilt anim-rise overflow-hidden rounded-[18px] border bg-panel shadow-[var(--depth-card)] ${
        state === "pending" ? "border-amber-border" : "border-border"
      }`}
    >
      <header className={`flex flex-wrap items-center justify-between gap-2.5 border-b border-border px-4 py-3 sm:px-5 ${status.head}`}>
        <div className="flex items-center gap-2.5">
          <StatusMark state={state} />
          <span role="status" className={`text-[13px] font-semibold ${status.color}`}>{status.text}</span>
        </div>
        <span className="num text-[11px] text-muted">{approval.report_id}</span>
      </header>

      <div className="flex flex-col gap-3 p-4 sm:p-5">
        <h3 id={`${ids}-title`} className="text-xl font-semibold">{approval.title}</h3>
        <div className="max-h-80 overflow-y-auto text-sm text-text-2" tabIndex={0} role="region" aria-label={`Preview of ${approval.title}`}>
          <Markdown text={approval.preview_md} />
        </div>

        {!decided && (
          <div className="flex flex-wrap items-end gap-2.5 pt-1.5">
            <div className="flex min-w-0 flex-[1_1_240px] flex-col gap-1">
              <label htmlFor={`${ids}-note`} className="text-xs text-muted">Note (optional)</label>
              <input
                id={`${ids}-note`}
                value={note}
                onChange={(e) => setNote(e.target.value.slice(0, NOTE_MAX))}
                maxLength={NOTE_MAX}
                disabled={locked}
                placeholder="e.g. Share with the Khulna team"
                className="h-11 rounded-[10px] border border-border-strong bg-bg px-3 text-text placeholder:text-dim disabled:opacity-60"
              />
            </div>
            <button
              type="button"
              disabled={locked}
              onClick={() => onDecide(approval.report_id, "reject", note)}
              className="lift h-11 rounded-[10px] border border-border-strong px-[18px] font-semibold text-text disabled:cursor-not-allowed disabled:opacity-50"
            >
              Reject
            </button>
            <button
              type="button"
              disabled={locked}
              onClick={() => onDecide(approval.report_id, "approve", note)}
              className="lift h-11 rounded-[10px] bg-amber px-[18px] font-semibold text-on-amber shadow-[0_4px_0_var(--amber-key)] disabled:cursor-not-allowed disabled:opacity-50"
            >
              Approve
            </button>
          </div>
        )}
      </div>
    </section>
  );
}

function StatusMark({ state }: { state: ApprovalState }) {
  if (state === "approved" || state === "rejected") {
    const Icon = state === "approved" ? CheckIcon : CloseIcon;
    return (
      <span
        aria-hidden
        className={`anim-pop-badge flex h-[22px] w-[22px] items-center justify-center rounded-full ${
          state === "approved" ? "bg-cyan text-on-cyan" : "bg-orange text-bg"
        }`}
      >
        <Icon className="h-3 w-3" />
      </span>
    );
  }
  return (
    <span
      aria-hidden
      className={`anim-pulse h-2.5 w-2.5 rounded-full ${state === "pending" ? "bg-amber" : "bg-cyan"}`}
      style={{ "--pulse-color": state === "pending" ? "var(--amber-glow)" : "var(--cyan-glow)" } as React.CSSProperties}
    />
  );
}

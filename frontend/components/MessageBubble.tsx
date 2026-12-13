"use client";

// One chat message. Assistant messages show, in order: charts, the markdown answer, sources,
// the approval card, an error (with "Try again"), a warning for unverified numbers/citations,
// and a footer with totals and a "View trace" button.

import { formatMs, formatNumber } from "@/lib/format";
import type { ChatMessage } from "@/lib/types";
import ApprovalCard from "./ApprovalCard";
import ChartCard from "./ChartCard";
import { AlertIcon, RetryIcon, TraceIcon } from "./Icons";
import Markdown from "./Markdown";
import SourceChips from "./SourceChips";

type Props = {
  message: ChatMessage;
  busy: boolean;
  selected: boolean; // its trace is the one shown in the trace panel
  onDecide: (reportId: string, decision: "approve" | "reject", note: string) => void;
  onRetry: (question: string) => void;
  onShowTrace: (id: string) => void;
};

export default function MessageBubble({ message, busy, selected, onDecide, onRetry, onShowTrace }: Props) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-accent px-4 py-2.5 text-on-accent">
          <span className="sr-only">You: </span>
          {message.text}
        </div>
      </div>
    );
  }

  const { done } = message;
  const unverified = [...(done?.unverified_numbers ?? []), ...(done?.unverified_citations ?? [])];
  const empty = !message.text && !message.charts.length && !message.approval && !message.error;

  return (
    <article className="flex flex-col gap-3" aria-busy={message.pending}>
      <span className="sr-only">BizPilot:</span>
      {message.pending && empty && <TypingDots />}

      {message.charts.map((spec, i) => (
        <ChartCard key={i} spec={spec} />
      ))}

      {message.text && (
        <div className="rounded-2xl rounded-tl-md border border-border bg-surface px-4 py-3 text-fg">
          <Markdown text={message.text} />
        </div>
      )}

      <SourceChips sources={message.sources} />

      {message.approval && <ApprovalCard approval={message.approval} disabled={busy} onDecide={onDecide} />}

      {message.error && (
        <div role="alert" className="flex flex-wrap items-start gap-2 rounded-xl border border-danger-border bg-danger-bg px-4 py-3 text-sm text-danger-fg">
          <AlertIcon className="mt-0.5 h-4 w-4 shrink-0" />
          <p className="min-w-0 flex-1">{message.error}</p>
          {message.retry && (
            <button
              type="button"
              disabled={busy}
              onClick={() => onRetry(message.retry!)}
              className="inline-flex items-center gap-1 rounded-md border border-danger-border bg-surface px-2.5 py-1 text-xs font-semibold text-danger-fg hover:brightness-95 disabled:opacity-50"
            >
              <RetryIcon className="h-3.5 w-3.5" />
              Try again
            </button>
          )}
        </div>
      )}

      {unverified.length > 0 && (
        <div className="flex items-start gap-2 rounded-lg border border-warn-border bg-warn-bg px-3 py-2 text-xs text-warn-fg">
          <AlertIcon className="mt-px h-3.5 w-3.5 shrink-0" />
          <p>
            <span className="font-semibold">Could not verify:</span> {unverified.join(", ")}
            <span className="block opacity-90">These were not found in the tool results or cited documents.</span>
          </p>
        </div>
      )}

      {!message.pending && (message.traces.length > 0 || done) && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
          {done && (
            <span>
              {formatNumber(done.total_tokens)} tokens · {formatMs(done.total_ms)}
            </span>
          )}
          <button
            type="button"
            onClick={() => onShowTrace(message.id)}
            aria-pressed={selected}
            className={`inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 font-medium hover:bg-surface-2 hover:text-fg ${
              selected ? "text-accent-text" : ""
            }`}
          >
            <TraceIcon className="h-3.5 w-3.5" />
            View trace
          </button>
        </div>
      )}
    </article>
  );
}

function TypingDots() {
  return (
    <div className="flex w-fit items-center gap-1 rounded-2xl rounded-tl-md border border-border bg-surface px-4 py-3" aria-hidden>
      {[0, 150, 300].map((delay) => (
        <span
          key={delay}
          className="h-2 w-2 animate-bounce rounded-full bg-muted"
          style={{ animationDelay: `${delay}ms` }}
        />
      ))}
    </div>
  );
}

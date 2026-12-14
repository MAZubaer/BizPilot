"use client";

// One chat message. The user's question is a bubble on the right. An answer shows, in order:
// the markdown text, charts, "Not checked" boxes, cited sources, the approval card, an error
// (with "Try again"), a warning for unverified numbers/citations, and a meta row
// (✓ verified · tokens · seconds · View trace). Answers rise in when they appear.

import { splitNotChecked, verifiedLabel } from "@/lib/answer";
import { formatMs, formatNumber } from "@/lib/format";
import type { ChatMessage } from "@/lib/types";
import ApprovalCard from "./ApprovalCard";
import ChartCard from "./ChartCard";
import { AlertIcon, RetryIcon } from "./Icons";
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
      <div className="anim-rise max-w-[85%] self-end whitespace-pre-wrap rounded-[14px_14px_4px_14px] border border-bubble-border bg-bubble px-3.5 py-2.5 sm:max-w-[80%]">
        <span className="sr-only">You: </span>
        {message.text}
      </div>
    );
  }

  const { done } = message;
  const { body, notChecked } = splitNotChecked(message.text);
  const unverified = [...(done?.unverified_numbers ?? []), ...(done?.unverified_citations ?? [])];
  const verified = verifiedLabel(message);
  const empty = !message.text && !message.charts.length && !message.approval && !message.error;

  return (
    <article className="anim-rise flex min-w-0 flex-col gap-3" aria-busy={message.pending}>
      <span className="sr-only">BizPilot:</span>
      {message.pending && empty && <TypingDots />}

      {body && <Markdown text={body} className="text-[15px] text-text" />}

      {message.charts.map((spec, i) => (
        <ChartCard key={i} spec={spec} />
      ))}

      {notChecked.map((line, i) => (
        <div key={i} className="rounded-[10px] border border-dashed border-border-strong bg-panel-2 px-3 py-2.5 text-[13px] text-text-2">
          <Markdown text={`**Not checked:** ${line}`} />
        </div>
      ))}

      <SourceChips sources={message.sources} />

      {message.approval && <ApprovalCard approval={message.approval} disabled={busy} onDecide={onDecide} />}

      {message.error && (
        <div role="alert" className="flex flex-wrap items-start gap-2 rounded-tile border border-orange-border bg-orange-bg px-4 py-3 text-sm text-orange-text">
          <AlertIcon className="mt-0.5 h-4 w-4 shrink-0" />
          <p className="min-w-0 flex-1">{message.error}</p>
          {message.retry && (
            <button
              type="button"
              disabled={busy}
              onClick={() => onRetry(message.retry!)}
              className="lift inline-flex min-h-9 items-center gap-1 pointer-coarse:min-h-11 rounded-btn border border-orange-border bg-panel px-3 text-xs font-semibold text-orange-text disabled:opacity-50"
            >
              <RetryIcon className="h-3.5 w-3.5" />
              Try again
            </button>
          )}
        </div>
      )}

      {unverified.length > 0 && (
        <div className="flex items-start gap-2 rounded-tile border border-amber-border bg-amber-bg px-3 py-2 text-xs text-amber-text">
          <AlertIcon className="mt-px h-3.5 w-3.5 shrink-0" />
          <p>
            <span className="font-semibold">Could not verify:</span> {unverified.join(", ")}
            <span className="block opacity-90">These were not found in the tool results or cited documents.</span>
          </p>
        </div>
      )}

      {!message.pending && (message.traces.length > 0 || done) && (
        <div className="num flex flex-wrap items-center gap-x-3 text-[11px] text-muted">
          {verified && <span className="text-cyan-text">✓ {verified}</span>}
          {done && <span>{formatNumber(done.total_tokens)} tokens</span>}
          {done && <span>{formatMs(done.total_ms)}</span>}
          <button
            type="button"
            onClick={() => onShowTrace(message.id)}
            aria-pressed={selected}
            className={`inline-flex min-h-8 items-center text-cyan-text hover:underline pointer-coarse:min-h-11 pointer-coarse:px-2 ${selected ? "font-semibold underline" : ""}`}
          >
            View trace
          </button>
        </div>
      )}
    </article>
  );
}

function TypingDots() {
  return (
    <div className="flex w-fit items-center gap-1.5 rounded-[14px] border border-border bg-panel px-4 py-3" aria-hidden>
      {[0, 150, 300].map((delay) => (
        <span key={delay} className="h-2 w-2 animate-bounce rounded-full bg-cyan" style={{ animationDelay: `${delay}ms` }} />
      ))}
    </div>
  );
}

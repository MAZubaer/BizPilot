"use client";

// The centre column: messages (or sample questions on an empty chat), the live status line
// while a request runs, and the input (max 1,000 characters, disabled while a request runs).
// The streaming itself (POST + SSE) lives in lib/useChat.ts.

import { useEffect, useId, useRef, useState } from "react";
import { formatNumber } from "@/lib/format";
import type { ChatMessage } from "@/lib/types";
import { SendIcon } from "./Icons";
import MessageBubble from "./MessageBubble";
import SampleQuestions from "./SampleQuestions";

export const MAX_CHARS = 1000; // same limit as the backend

type Props = {
  messages: ChatMessage[];
  busy: boolean;
  status: string;
  samples: string[] | null;
  samplesFailed: boolean;
  tracedId?: string;
  onSend: (text: string) => void;
  onDecide: (reportId: string, decision: "approve" | "reject", note: string) => void;
  onShowTrace: (id: string) => void;
};

export default function ChatWindow(props: Props) {
  const { messages, busy, status, samples, samplesFailed, tracedId, onSend, onDecide, onShowTrace } = props;
  const [draft, setDraft] = useState("");
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const nearBottom = useRef(true);
  const ids = useId();

  // Follow new content while the user is at the bottom; leave them alone if they scrolled up.
  useEffect(() => {
    const el = scrollRef.current;
    if (el && nearBottom.current) el.scrollTop = el.scrollHeight;
  }, [messages]);

  // Give the focus back to the input when a request ends.
  useEffect(() => {
    if (!busy) inputRef.current?.focus();
  }, [busy]);

  function submit(text = draft) {
    if (busy || !text.trim()) return;
    nearBottom.current = true;
    onSend(text);
    setDraft("");
  }

  const left = MAX_CHARS - draft.length;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div
        ref={scrollRef}
        onScroll={(e) => {
          const el = e.currentTarget;
          nearBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
        }}
        className="min-h-0 flex-1 overflow-y-auto"
      >
        <div className="mx-auto flex w-full max-w-3xl flex-col gap-5 px-4 py-6">
          {messages.length === 0 ? (
            <div className="py-6 sm:py-12">
              <h2 className="text-2xl font-semibold tracking-tight text-fg">Ask about Nobo Industries</h2>
              <p className="mt-2 max-w-xl text-muted">
                Sales, targets, purchase orders and company policies. BizPilot plans the work, queries
                the data, searches the policies and shows every step in the trace panel.
              </p>
              <h3 className="mb-3 mt-8 text-xs font-semibold uppercase tracking-wide text-muted">Try one of these</h3>
              <SampleQuestions
                variant="cards"
                questions={samples}
                failed={samplesFailed}
                disabled={busy}
                onPick={(q) => submit(q)}
              />
            </div>
          ) : (
            <div role="log" aria-label="Conversation" aria-live="off" className="flex flex-col gap-5">
              {messages.map((m) => (
                <MessageBubble
                  key={m.id}
                  message={m}
                  busy={busy}
                  selected={m.id === tracedId}
                  onDecide={onDecide}
                  onRetry={(q) => submit(q)}
                  onShowTrace={onShowTrace}
                />
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="border-t border-border bg-surface/80 backdrop-blur">
        <div className="mx-auto w-full max-w-3xl px-4 pb-3 pt-2">
          <div role="status" aria-live="polite" className="flex min-h-6 items-center gap-2 text-sm text-muted">
            {busy && (
              <>
                <span className="h-3 w-3 animate-spin rounded-full border-2 border-muted border-t-transparent" aria-hidden />
                {status}
              </>
            )}
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              submit();
            }}
            className="flex items-end gap-2"
          >
            <label htmlFor={`${ids}-input`} className="sr-only">
              Your question
            </label>
            <textarea
              ref={inputRef}
              id={`${ids}-input`}
              value={draft}
              onChange={(e) => setDraft(e.target.value.slice(0, MAX_CHARS))}
              onKeyDown={(e) => {
                // Enter sends, Shift+Enter adds a new line (not while an IME is composing).
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  submit();
                }
              }}
              maxLength={MAX_CHARS}
              rows={2}
              disabled={busy}
              placeholder={busy ? "Working on your request…" : "Ask a question about sales, purchases or policies…"}
              aria-describedby={`${ids}-count`}
              className="max-h-40 min-h-12 flex-1 resize-none rounded-xl border border-border bg-surface px-3.5 py-2.5 text-fg [field-sizing:content] placeholder:text-muted disabled:opacity-60"
            />
            <button
              type="submit"
              disabled={busy || !draft.trim()}
              aria-label="Send"
              className="inline-flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-accent text-on-accent hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <SendIcon />
            </button>
          </form>
          <div className="mt-1 flex justify-between text-xs text-muted">
            <span>Enter to send · Shift+Enter for a new line</span>
            <span id={`${ids}-count`} className={left < 50 ? "font-semibold text-warn-fg" : ""}>
              {formatNumber(draft.length)} / {formatNumber(MAX_CHARS)}
              <span className="sr-only"> characters</span>
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}

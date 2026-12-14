"use client";

// The question box: Enter sends, Shift+Enter adds a line, max 1,000 characters (same as the
// backend), disabled while a request runs. "floating" on the home screen (bottom, cyan glow),
// "docked" under a conversation.

import { useEffect, useId, useRef, useState } from "react";
import { formatNumber } from "@/lib/format";
import { SendIcon } from "./Icons";

export const MAX_CHARS = 1000;

type Props = {
  variant: "floating" | "docked";
  busy: boolean;
  placeholder?: string;
  onSend: (text: string) => void;
};

export default function Composer({ variant, busy, placeholder, onSend }: Props) {
  const [draft, setDraft] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);
  const id = useId();

  // Give the focus back to the box when a request ends (not on first load: no keyboard pop-up on phones).
  const wasBusy = useRef(busy);
  useEffect(() => {
    if (wasBusy.current && !busy) ref.current?.focus({ preventScroll: true });
    wasBusy.current = busy;
  }, [busy]);

  function submit() {
    if (busy || !draft.trim()) return;
    onSend(draft);
    setDraft("");
  }

  const left = MAX_CHARS - draft.length;
  const floating = variant === "floating";

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
      className={`flex items-end gap-2.5 rounded-card border border-cyan-border py-2 pl-4 pr-2 shadow-composer has-[textarea:focus-visible]:outline-2 has-[textarea:focus-visible]:outline-offset-2 has-[textarea:focus-visible]:outline-cyan ${
        floating ? "bg-[var(--glass)] backdrop-blur" : "bg-panel"
      }`}
    >
      <label htmlFor={`${id}-q`} className="sr-only">Ask BizPilot</label>
      <textarea
        ref={ref}
        id={`${id}-q`}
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
        rows={1}
        disabled={busy}
        placeholder={busy ? "Working on your request…" : (placeholder ?? "Ask about sales, targets or company policy…")}
        aria-describedby={`${id}-count`}
        className="max-h-40 min-h-11 min-w-0 flex-1 resize-none bg-transparent py-2.5 text-[15px] text-text outline-none [field-sizing:content] placeholder:text-muted disabled:opacity-60"
      />
      <span id={`${id}-count`} className={`num mb-3 shrink-0 text-[11px] ${left < 50 ? "font-semibold text-amber-text" : "text-dim"}`}>
        {formatNumber(draft.length)}/{formatNumber(MAX_CHARS)}
        <span className="sr-only"> characters</span>
      </span>
      <button
        type="submit"
        disabled={busy || !draft.trim()}
        aria-label="Send"
        className="lift flex h-11 w-11 shrink-0 items-center justify-center rounded-tile bg-cyan text-on-cyan shadow-[0_4px_0_var(--cyan-key)] disabled:cursor-not-allowed disabled:opacity-50"
      >
        <SendIcon />
      </button>
    </form>
  );
}

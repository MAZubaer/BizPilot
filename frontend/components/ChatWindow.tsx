"use client";

// The conversation: messages, the live status line while a request runs, and the question box
// (docked under the messages). The streaming itself (POST + SSE) lives in lib/useChat.ts.
// An empty chat shows the home screen instead (components/Home.tsx).

import { useEffect, useRef } from "react";
import type { ChatMessage } from "@/lib/types";
import Composer from "./Composer";
import MessageBubble from "./MessageBubble";

type Props = {
  messages: ChatMessage[];
  busy: boolean;
  status: string;
  tracedId?: string;
  onSend: (text: string) => void;
  onDecide: (reportId: string, decision: "approve" | "reject", note: string) => void;
  onShowTrace: (id: string) => void;
};

export default function ChatWindow({ messages, busy, status, tracedId, onSend, onDecide, onShowTrace }: Props) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const nearBottom = useRef(true);

  // Follow new content while the user is at the bottom; leave them alone if they scrolled up.
  useEffect(() => {
    const el = scrollRef.current;
    if (el && nearBottom.current) el.scrollTop = el.scrollHeight;
  }, [messages]);

  function send(text: string) {
    nearBottom.current = true;
    onSend(text);
  }

  const pending = messages.some((m) => m.approval?.state === "pending");
  const title = messages.find((m) => m.role === "user")?.text ?? "Conversation";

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
        <h1 className="sr-only">{`Chat: ${title}`}</h1>
        <div role="log" aria-label="Conversation" aria-live="off" className="mx-auto flex w-full max-w-[980px] flex-col gap-5 px-4 py-7 sm:px-8">
          {messages.map((m) => (
            <MessageBubble
              key={m.id}
              message={m}
              busy={busy}
              selected={m.id === tracedId}
              onDecide={onDecide}
              onRetry={send}
              onShowTrace={onShowTrace}
            />
          ))}
        </div>
      </div>

      <div className="mx-auto w-full max-w-[980px] px-4 pb-4 sm:px-8">
        <div role="status" aria-live="polite" className="flex min-h-6 items-center gap-2 font-mono text-xs text-cyan">
          {busy && (
            <>
              <span className="anim-pulse h-2 w-2 rounded-full bg-cyan" aria-hidden />
              {status}
            </>
          )}
        </div>
        <Composer
          variant="docked"
          busy={busy}
          onSend={send}
          placeholder={pending ? "Approve or reject the report to continue" : "Ask a follow-up…"}
        />
      </div>
    </div>
  );
}

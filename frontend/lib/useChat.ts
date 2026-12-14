"use client";

// All chat state in one hook: messages, the running request, the live status line and
// which message's trace the trace panel shows. Components only render what this returns.

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { CONNECTION_LOST, FriendlyError, RETRYABLE, errorText, getTraces, streamPost } from "./api";
import {
  getSessionId, listRecent, loadMessages, messageId, resetSessionId, saveMessages, subscribeRecent, switchSession,
} from "./storage";
import { statusLine } from "./trace";
import type { ApprovalState, ChatMessage, DoneInfo } from "./types";

function emptyMessage(role: ChatMessage["role"], text = ""): ChatMessage {
  return { id: messageId(), role, text, charts: [], sources: [], traces: [], pending: false };
}

const NO_RECENT: never[] = [];
const noRecent = () => NO_RECENT; // server snapshot (never used: the app renders in the browser only)

export function useChat() {
  // The hook runs in the browser only (the app shell uses `use(browser())`), so it can read storage here.
  const [sessionId, setSessionId] = useState(getSessionId);
  const [messages, setMessages] = useState<ChatMessage[]>(() => loadMessages(sessionId));
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const recent = useSyncExternalStore(subscribeRecent, listRecent, noRecent);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => saveMessages(sessionId, messages), [sessionId, messages]);

  const patch = useCallback((id: string, change: (m: ChatMessage) => Partial<ChatMessage>) => {
    setMessages((all) => all.map((m) => (m.id === id ? { ...m, ...change(m) } : m)));
  }, []);

  /** Send one request and stream its events into the assistant message `id`. */
  const run = useCallback(
    async (path: string, body: object, id: string, retry?: string): Promise<DoneInfo | null> => {
      const controller = new AbortController();
      abortRef.current = controller;
      setBusy(true);
      setStatus(statusLine(undefined, path === "/api/approve"));
      setSelectedId(id);
      let done: DoneInfo | null = null;
      try {
        for await (const ev of streamPost(path, body, controller.signal)) {
          switch (ev.event) {
            case "trace":
              patch(id, (m) => ({ traces: [...m.traces, ev.data] }));
              setStatus(statusLine(ev.data));
              break;
            case "chart":
              patch(id, (m) => ({ charts: [...m.charts, ev.data] }));
              break;
            case "sources":
              patch(id, () => ({ sources: ev.data }));
              break;
            case "approval":
              patch(id, () => ({ approval: { ...ev.data, state: "pending" } }));
              break;
            case "token":
              patch(id, (m) => ({ text: m.text + ev.data.text }));
              break;
            case "error":
              patch(id, () => ({ error: errorText(ev.data), retry: RETRYABLE.has(ev.data.code) ? retry : undefined }));
              break;
            case "done":
              done = ev.data;
              patch(id, () => ({ done: ev.data }));
              break;
          }
        }
        if (!done) patch(id, (m) => ({ error: m.error ?? CONNECTION_LOST, retry }));
      } catch (err) {
        if (controller.signal.aborted) return null; // "New chat" cancelled it
        const message = err instanceof FriendlyError ? err.message : CONNECTION_LOST;
        patch(id, () => ({ error: message, retry }));
      } finally {
        patch(id, () => ({ pending: false }));
        if (abortRef.current === controller) {
          abortRef.current = null;
          setBusy(false);
          setStatus("");
        }
      }
      return done;
    },
    [patch],
  );

  const send = useCallback(
    (text: string) => {
      const question = text.trim();
      if (!question || busy) return;
      const answer = { ...emptyMessage("assistant"), pending: true };
      setMessages((all) => [...all, emptyMessage("user", question), answer]);
      void run("/api/chat", { session_id: sessionId, message: question }, answer.id, question);
    },
    [busy, run, sessionId],
  );

  /** Approve or reject a report, then show the final status on every card for that report. */
  const decide = useCallback(
    async (reportId: string, decision: "approve" | "reject", note: string) => {
      if (busy) return;
      const setCards = (state: ApprovalState) =>
        setMessages((all) =>
          all.map((m) => (m.approval?.report_id === reportId ? { ...m, approval: { ...m.approval, state } } : m)),
        );
      const title = messages.find((m) => m.approval?.report_id === reportId)?.approval?.title ?? "the report";
      const label = `${decision === "approve" ? "Approved" : "Rejected"}: ${title}${note.trim() ? `\n\nNote: ${note.trim()}` : ""}`;
      const answer = { ...emptyMessage("assistant"), pending: true };
      setCards("running");
      setMessages((all) => [...all, emptyMessage("user", label), answer]);
      const body = { session_id: sessionId, report_id: reportId, decision, note: note.trim() || undefined };
      const done = await run("/api/approve", body, answer.id);
      const final = done?.report?.status;
      setCards(final === "approved" || final === "rejected" ? final : "pending");
    },
    [busy, messages, run, sessionId],
  );

  /** Switch to another chat (a new one, or a recent one with its saved messages). Cancels a running request. */
  const switchTo = useCallback((id: string) => {
    abortRef.current?.abort();
    abortRef.current = null;
    setSessionId(id);
    setMessages(loadMessages(id));
    setSelectedId(null);
    setBusy(false);
    setStatus("");
  }, []);

  const newChat = useCallback(() => switchTo(resetSessionId()), [switchTo]);

  /** Open a recent chat: its messages from the browser, its memory from the backend (same session id). */
  const openChat = useCallback(
    (id: string) => {
      if (id !== sessionId) switchTo(switchSession(id));
    },
    [sessionId, switchTo],
  );

  /** Show a past answer's trace: the rows saved in Neon (GET /api/traces), else the ones in memory. */
  const showTrace = useCallback(
    (id: string) => {
      setSelectedId(id);
      const message = messages.find((m) => m.id === id);
      const requestId = message?.done?.request_id;
      if (!requestId || message.pending) return;
      getTraces(requestId)
        .then((rows) => rows.length && patch(id, () => ({ traces: rows })))
        .catch(() => undefined); // keep the rows we already have
    },
    [messages, patch],
  );

  // The trace panel shows the selected message, else the latest assistant message.
  const traced =
    messages.find((m) => m.id === selectedId) ?? [...messages].reverse().find((m) => m.role === "assistant");

  return { sessionId, messages, busy, status, traced, recent, send, decide, newChat, openChat, showTrace };
}

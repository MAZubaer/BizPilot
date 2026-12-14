// Helpers for showing an assistant answer (components/MessageBubble.tsx).

import type { ChatMessage } from "./types";

// "Not checked: …" lines say what the agents could not check (backend/app/agents/report_agent.py
// always keeps them). They may come as a list item or in bold.
const NOT_CHECKED = /^\s*(?:[-*]\s+)?(?:\*\*)?Not checked:(?:\*\*)?\s*/i;

/** Split the "Not checked: …" lines out of an answer so they get their own box (kept word for word). */
export function splitNotChecked(text: string): { body: string; notChecked: string[] } {
  const body: string[] = [];
  const notChecked: string[] = [];
  for (const line of text.split("\n")) {
    if (NOT_CHECKED.test(line)) notChecked.push(line.replace(NOT_CHECKED, "").trim());
    else body.push(line);
  }
  return { body: body.join("\n").trim(), notChecked };
}

/**
 * The ✓ label under a finished answer: "numbers verified", or "numbers and citations verified"
 * when it cites policy sections. null when anything was not verified, the request failed or is
 * still running (then no ✓ is shown).
 */
export function verifiedLabel(message: ChatMessage): string | null {
  const { done } = message;
  if (!done || message.pending || message.error || done.status === "error" || !message.text) return null;
  if (done.unverified_numbers.length || done.unverified_citations.length) return null;
  return message.sources.some((s) => s.cited !== false) ? "numbers and citations verified" : "numbers verified";
}

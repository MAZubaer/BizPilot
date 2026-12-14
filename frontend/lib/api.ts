// Calls to the FastAPI backend. All paths are relative (/api/...): in local dev Next.js
// forwards them to port 8000 (next.config.ts); on Vercel the vercel.json rewrite does.

import { readChatEvents } from "./sse";
import type { ChatEvent, Kpis, TraceRow } from "./types";

/** An error whose message is safe to show to the user as is. */
export class FriendlyError extends Error {}

export const MESSAGES = {
  network: "Could not reach the BizPilot server. Check your connection and try again.",
  server: "The server is not responding right now. Please try again in a moment.",
  tooMany: "Too many requests from your network. Please wait a few minutes and try again.",
  invalidMessage: "Please write a question of 1 to 1,000 characters.",
  invalidSession: "Your chat session is no longer valid. Start a New chat and try again.",
  invalidOther: "That request could not be sent. Please refresh the page and try again.",
};

export const CONNECTION_LOST = "Connection lost, try again.";

// Friendly text per `error` event code (backend/app/streaming.py).
const ERROR_CODES: Record<string, string> = {
  llm_unavailable: "All AI models are busy right now (free-tier limits). Please try again in a minute.",
  awaiting_approval: "A report is waiting for your approval. Approve or reject it first.",
  timeout: "This request took too long and was stopped. Try a narrower question.",
  internal: "Something went wrong while answering. Please try again.",
};

/** The text to show for an `error` event. The server's own message is used only when it is
 * a short plain sentence (e.g. which report is waiting), never JSON or a stack trace. */
export function errorText(err: { message?: unknown; code?: unknown }): string {
  const msg = typeof err.message === "string" ? err.message : "";
  const plain = msg.length > 0 && msg.length < 240 && !/[{}<>]|Traceback|Error:/.test(msg);
  const code = typeof err.code === "string" ? err.code : "";
  if (code === "awaiting_approval" && plain) return msg;
  return ERROR_CODES[code] ?? (plain ? msg : ERROR_CODES.internal);
}

/** Codes where sending the same question again makes sense. */
export const RETRYABLE = new Set(["llm_unavailable", "timeout", "internal"]);

/** Turn a non-200 response into a friendly sentence (never raw JSON or a stack trace). */
export async function httpErrorMessage(res: Response): Promise<string> {
  let detail = "";
  try {
    const body = await res.json();
    if (typeof body?.error === "string") detail = body.error;
  } catch {
    // not JSON (e.g. a proxy error page)
  }
  if (res.status === 429) return detail && detail.length < 200 ? detail : MESSAGES.tooMany;
  if (res.status === 422) {
    if (detail.includes("message")) return MESSAGES.invalidMessage;
    if (detail.includes("session_id")) return MESSAGES.invalidSession;
    return MESSAGES.invalidOther;
  }
  return MESSAGES.server;
}

/** POST a JSON body and yield the streamed events. Throws FriendlyError for HTTP errors. */
export async function* streamPost(path: string, body: object, signal?: AbortSignal): AsyncGenerator<ChatEvent> {
  let res: Response;
  try {
    res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      cache: "no-store",
      signal,
    });
  } catch (err) {
    if (signal?.aborted) throw err;
    throw new FriendlyError(MESSAGES.network);
  }
  if (!res.ok) throw new FriendlyError(await httpErrorMessage(res));
  yield* readChatEvents(res);
}

export async function getSamples(): Promise<string[]> {
  const res = await fetch("/api/samples", { cache: "no-store" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const body = await res.json();
  return Array.isArray(body.questions) ? body.questions : [];
}

export async function getTraces(requestId: string): Promise<TraceRow[]> {
  const res = await fetch(`/api/traces?request_id=${encodeURIComponent(requestId)}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const body = await res.json();
  return Array.isArray(body.traces) ? body.traces : [];
}

/** Home-screen numbers (no LLM on the server; cached there, so this is cheap). */
export async function getKpis(): Promise<Kpis> {
  const res = await fetch("/api/kpis", { cache: "no-store" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as Kpis;
}

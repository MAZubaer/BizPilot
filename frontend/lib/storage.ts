// Browser storage, always inside try/catch: localStorage can be missing or blocked
// (private windows, strict privacy settings). Then we fall back to memory.

import type { ChatMessage } from "./types";

const SESSION_KEY = "bizpilot.session_id";
const MESSAGES_KEY = "bizpilot.messages";
const SESSION_RE = /^[A-Za-z0-9_-]{8,64}$/; // same rule as the backend (config.SESSION_ID_PATTERN)
const MAX_SAVED = 40;

let memorySessionId: string | null = null;

function randomId(): string {
  try {
    return crypto.randomUUID().replace(/-/g, "");
  } catch {
    return Math.random().toString(36).slice(2) + Date.now().toString(36);
  }
}

export function newSessionId(): string {
  return `s-${randomId()}`;
}

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string | null): void {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // storage full or blocked: the in-memory copy still works for this page
  }
}

/** The saved session id, or a new one (saved if possible). */
export function getSessionId(): string {
  const saved = read(SESSION_KEY) ?? memorySessionId;
  if (saved && SESSION_RE.test(saved)) return saved;
  return resetSessionId();
}

/** "New chat": a fresh session id; the old conversation's saved messages are removed. */
export function resetSessionId(): string {
  const id = newSessionId();
  memorySessionId = id;
  write(SESSION_KEY, id);
  write(MESSAGES_KEY, null);
  return id;
}

/** Messages of this session saved in the browser (the backend keeps the real memory). */
export function loadMessages(sessionId: string): ChatMessage[] {
  try {
    const saved = JSON.parse(read(MESSAGES_KEY) ?? "null");
    if (saved?.sessionId !== sessionId || !Array.isArray(saved.messages)) return [];
    // A request that was still running when the page closed cannot be resumed.
    return (saved.messages as ChatMessage[]).map((m) =>
      m.pending ? { ...m, pending: false, error: m.error ?? "Connection lost, try again." } : m,
    );
  } catch {
    return [];
  }
}

export function saveMessages(sessionId: string, messages: ChatMessage[]): void {
  write(MESSAGES_KEY, JSON.stringify({ sessionId, messages: messages.slice(-MAX_SAVED) }));
}

export function messageId(): string {
  return `m-${randomId()}`;
}

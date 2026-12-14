// Browser storage, always inside try/catch: localStorage can be missing or blocked
// (private windows, strict privacy settings). Then we fall back to memory.
//
// Keys:
//   bizpilot.session_id      the current chat's session id (the backend keeps its memory under it)
//   bizpilot.chat.<id>       the messages of one chat (last MAX_SAVED)
//   bizpilot.recent          the recent chats for the sidebar: [{id, title, updatedAt}], newest first

import type { ChatMessage } from "./types";

const SESSION_KEY = "bizpilot.session_id";
const RECENT_KEY = "bizpilot.recent";
const CHAT_PREFIX = "bizpilot.chat.";
const OLD_MESSAGES_KEY = "bizpilot.messages"; // before recent chats: one saved chat only
const SESSION_RE = /^[A-Za-z0-9_-]{8,64}$/; // same rule as the backend (config.SESSION_ID_PATTERN)
const MAX_SAVED = 40; // messages per chat
const MAX_RECENT = 8; // chats kept; older ones are deleted
const TITLE_CHARS = 80;

export type RecentChat = { id: string; title: string; updatedAt: number };

let memorySessionId: string | null = null;
let recentCache: { raw: string; list: RecentChat[] } | null = null; // parsed list for the stored text
const recentListeners = new Set<() => void>();
const memory = new Map<string, string>(); // used when localStorage is blocked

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
    return memory.get(key) ?? null; // storage blocked: this page's copy
  }
}

function write(key: string, value: string | null): void {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // storage full or blocked: keep an in-memory copy for this page
    if (value === null) memory.delete(key);
    else memory.set(key, value);
  }
}

/** The saved session id, or a new one (saved if possible). */
export function getSessionId(): string {
  const saved = read(SESSION_KEY) ?? memorySessionId;
  if (saved && SESSION_RE.test(saved)) return saved;
  return resetSessionId();
}

/** "New chat": a fresh session id. The old chat stays in the recent list. */
export function resetSessionId(): string {
  return switchSession(newSessionId());
}

/** Make `id` the current chat (a recent chat the user opened). */
export function switchSession(id: string): string {
  memorySessionId = id;
  write(SESSION_KEY, id);
  return id;
}

/** Messages of this chat saved in the browser (the backend keeps the real memory). */
export function loadMessages(sessionId: string): ChatMessage[] {
  try {
    let saved = JSON.parse(read(CHAT_PREFIX + sessionId) ?? "null");
    if (!saved) saved = JSON.parse(read(OLD_MESSAGES_KEY) ?? "null"); // saved by an older version
    if (saved?.sessionId !== sessionId || !Array.isArray(saved.messages)) return [];
    // A request that was still running when the page closed cannot be resumed.
    return (saved.messages as ChatMessage[]).map((m) =>
      m.pending ? { ...m, pending: false, error: m.error ?? "Connection lost, try again." } : m,
    );
  } catch {
    return [];
  }
}

/** Save a chat and move it to the top of the recent list (chats with no question are not listed). */
export function saveMessages(sessionId: string, messages: ChatMessage[]): void {
  const first = messages.find((m) => m.role === "user");
  if (!first) return;
  write(CHAT_PREFIX + sessionId, JSON.stringify({ sessionId, messages: messages.slice(-MAX_SAVED) }));
  write(OLD_MESSAGES_KEY, null);
  const title = first.text.replace(/\s+/g, " ").slice(0, TITLE_CHARS);
  const others = listRecent().filter((c) => c.id !== sessionId);
  const recent = [{ id: sessionId, title, updatedAt: Date.now() }, ...others];
  for (const old of recent.slice(MAX_RECENT)) write(CHAT_PREFIX + old.id, null); // forget the oldest
  write(RECENT_KEY, JSON.stringify(recent.slice(0, MAX_RECENT)));
  recentListeners.forEach((notify) => notify());
}

/** For useSyncExternalStore: re-render when the recent list changes. */
export function subscribeRecent(notify: () => void): () => void {
  recentListeners.add(notify);
  return () => recentListeners.delete(notify);
}

/** Recent chats, newest first. Returns the same array while the stored list is unchanged
 * (useSyncExternalStore needs a stable snapshot). */
export function listRecent(): RecentChat[] {
  const raw = read(RECENT_KEY) ?? "[]";
  if (recentCache?.raw === raw) return recentCache.list;
  let list: RecentChat[] = [];
  try {
    const saved = JSON.parse(raw);
    if (Array.isArray(saved)) {
      list = saved.filter(
        (c): c is RecentChat => typeof c?.id === "string" && SESSION_RE.test(c.id) && typeof c.title === "string",
      );
    }
  } catch {
    // damaged entry: show no recent chats
  }
  recentCache = { raw, list };
  return list;
}

export function messageId(): string {
  return `m-${randomId()}`;
}

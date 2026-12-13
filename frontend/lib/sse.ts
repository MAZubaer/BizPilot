// Minimal Server-Sent Events reader built on fetch().
// We use fetch instead of EventSource because EventSource auto-reconnects when the
// stream ends and cannot send POST bodies (needed for /api/chat and /api/approve).

import type { ChatEvent } from "./types";

export type SSEEvent = { event: string; data: string };

/** Yield each SSE event from a fetch Response as soon as it arrives. */
export async function* readSSE(res: Response): AsyncGenerator<SSEEvent> {
  if (!res.body) throw new Error("Response has no body");
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value.replace(/\r\n/g, "\n");

    // Events are separated by a blank line ("\n\n").
    let sep: number;
    while ((sep = buffer.indexOf("\n\n")) !== -1) {
      const event = parseBlock(buffer.slice(0, sep));
      buffer = buffer.slice(sep + 2);
      if (event) yield event;
    }
  }
}

/** Turn one "event: x\ndata: y" block into {event, data}. Comment-only blocks
 * (": heartbeat", sent every 10 s to keep proxies from closing the stream) give null. */
export function parseBlock(block: string): SSEEvent | null {
  let event = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
  }
  return data.length ? { event, data: data.join("\n") } : null;
}

const KNOWN = new Set(["trace", "chart", "sources", "approval", "token", "error", "done"]);

/** The BizPilot events of a stream, with their JSON data parsed. Unknown or broken events are skipped. */
export async function* readChatEvents(res: Response): AsyncGenerator<ChatEvent> {
  for await (const { event, data } of readSSE(res)) {
    if (!KNOWN.has(event)) continue;
    try {
      yield { event, data: JSON.parse(data) } as ChatEvent;
    } catch {
      // not JSON: ignore rather than show raw text
    }
  }
}

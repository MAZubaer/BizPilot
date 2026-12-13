import { describe, expect, it } from "vitest";
import { CONNECTION_LOST, MESSAGES, errorText, httpErrorMessage } from "@/lib/api";
import { formatBDT, formatMs, formatValue, labelFor } from "@/lib/format";
import { parseBlock, readChatEvents } from "@/lib/sse";
import { badgesFor, statusLine } from "@/lib/trace";
import type { TraceRow } from "@/lib/types";

function sseResponse(chunks: string[]): Response {
  const stream = new ReadableStream({
    start(controller) {
      for (const c of chunks) controller.enqueue(new TextEncoder().encode(c));
      controller.close();
    },
  });
  return new Response(stream);
}

const row = (over: Partial<TraceRow>): TraceRow => ({
  step: 1, kind: "llm", agent: "data", tool: null, model: "m", tokens_in: 10, tokens_out: 5, tokens_cached: 0,
  latency_ms: 100, input_summary: "groq, attempt 1", output_summary: null, error: null, ...over,
});

describe("SSE reader", () => {
  it("skips heartbeat comments and parses JSON events split across chunks", async () => {
    const res = sseResponse([
      ": heartbeat\n\n",
      'event: token\ndata: {"text":"Hel',
      'lo"}\n\nevent: unknown\ndata: {}\n\nevent: done\ndata: {"request_id":"abc"}\n\n',
    ]);
    const events = [];
    for await (const ev of readChatEvents(res)) events.push(ev);
    expect(events).toEqual([
      { event: "token", data: { text: "Hello" } },
      { event: "done", data: { request_id: "abc" } },
    ]);
  });

  it("returns null for a comment-only block", () => {
    expect(parseBlock(": heartbeat")).toBeNull();
  });
});

describe("formatting", () => {
  it("shows taka in lakh and crore", () => {
    expect(formatBDT(257632639)).toBe("BDT 25.76 crore");
    expect(formatBDT(257632639, true)).toBe("25.8 Cr");
    expect(formatBDT(450000, true)).toBe("4.5 L");
    expect(formatBDT(-4041083)).toBe("-BDT 40.41 lakh");
    expect(formatValue("revenue_bdt", 12000)).toBe("BDT 12,000");
    expect(formatValue("attainment_pct", 82.014)).toBe("82.01%");
    expect(labelFor("revenue_bdt")).toBe("Revenue (BDT)");
    expect(formatMs(7861)).toBe("7.9 s");
  });
});

describe("friendly errors", () => {
  it("maps error codes and never shows JSON or stack traces", () => {
    expect(errorText({ code: "llm_unavailable", message: "x" })).toMatch(/busy/);
    expect(errorText({ code: "awaiting_approval", message: "That report is not the one waiting." })).toBe(
      "That report is not the one waiting.",
    );
    expect(errorText({ code: "error", message: 'Traceback {"a": 1}' })).toMatch(/Something went wrong/);
    expect(CONNECTION_LOST).toBe("Connection lost, try again.");
  });

  it("uses the server's 429 message and a friendly 422 message", async () => {
    const r429 = new Response(JSON.stringify({ error: "Please wait a few minutes." }), { status: 429 });
    expect(await httpErrorMessage(r429)).toBe("Please wait a few minutes.");
    const r422 = new Response(JSON.stringify({ error: "Invalid message: too long" }), { status: 422 });
    expect(await httpErrorMessage(r422)).toBe(MESSAGES.invalidMessage);
    expect(await httpErrorMessage(new Response("<html>bad gateway</html>", { status: 502 }))).toBe(MESSAGES.server);
  });
});

describe("trace helpers", () => {
  it("marks failed attempts, the fallback after them and retries", () => {
    const rows = [
      row({ error: "RateLimitError: 429" }),
      row({ model: "qwen" }),
      row({ input_summary: "groq, attempt 2" }),
      row({ kind: "tool", tool: "analyse", error: "bad metric" }),
    ];
    expect(badgesFor(rows).map((b) => b.map((x) => x.label))).toEqual([["failed"], ["fallback"], ["retry"], ["error"]]);
  });

  it("describes the latest step", () => {
    expect(statusLine(undefined)).toBe("Supervisor planning…");
    expect(statusLine(row({ kind: "tool", tool: "analyse" }))).toBe("Data agent: analyse…");
    expect(statusLine(row({ agent: "doc", kind: "tool", tool: "doc_search" }))).toBe("Doc agent: searching policies…");
  });
});

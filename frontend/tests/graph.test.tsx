// Stage 4: the live agent graph, driven by mocked trace events (tests/fixtures/traces.json, rows
// shaped like the backend's). No backend, no LLM: fetch is mocked.

import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import TracePanel from "@/components/TracePanel";
import AgentGraph from "@/components/trace/AgentGraph";
import { graphFrom, groupInfo, groupsOf, liveActive, panelStatus, phaseOf, planOf, type NodeId, type NodeState } from "@/lib/graph";
import type { ChatMessage, DoneInfo, TraceRow } from "@/lib/types";
import { useChat } from "@/lib/useChat";
import { STAGE_MS } from "@/lib/useReplay";
import TRACES from "./fixtures/traces.json";

const T = TRACES as Record<keyof typeof TRACES, TraceRow[]>;

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  localStorage.clear();
});

/** The node states as one object, e.g. { supervisor: "done", doc: "skipped", ... }. */
function states(rows: TraceRow[], running: boolean, failed = false): Record<NodeId, NodeState> {
  const { nodes } = graphFrom(rows, { running, failed });
  return Object.fromEntries(Object.values(nodes).map((n) => [n.id, n.state])) as Record<NodeId, NodeState>;
}

/** Rows up to and including the first row matching `test` (what the stream has sent so far). */
function until(rows: TraceRow[], test: (r: TraceRow) => boolean): TraceRow[] {
  return rows.slice(0, rows.findIndex(test) + 1);
}

const done = (over: Partial<DoneInfo> = {}): DoneInfo => ({
  request_id: "3e4a0f5d2a7c4b9e1d6f8a0b2c4d5e6f", status: "done", total_tokens: 34112, total_ms: 30900,
  unverified_numbers: [], unverified_citations: [], report: null, ...over,
});
const message = (traces: TraceRow[], over: Partial<ChatMessage> = {}): ChatMessage => ({
  id: "a4", role: "assistant", text: "Yes.", charts: [], sources: [], traces, pending: false, done: done(), ...over,
});

describe("graph states from trace rows", () => {
  it("data only: live, the data agent is active and the doc agent is not in the plan", () => {
    const mid = until(T.dataOnly, (r) => r.kind === "tool");
    expect(planOf(mid)).toEqual(["data"]);
    expect(states(mid, true)).toEqual({ supervisor: "done", doc: "skipped", data: "active", report: "idle", final: "idle" });
    expect(states(T.dataOnly, false)).toEqual({ supervisor: "done", doc: "skipped", data: "done", report: "skipped", final: "done" });
  });

  it("before any row the supervisor is planning", () => {
    expect(states([], true).supervisor).toBe("active");
    expect(panelStatus("running", [], message([])).text).toBe("Supervisor planning…");
  });

  it("doc only: data is not used", () => {
    expect(states(T.docOnly, false)).toEqual({ supervisor: "done", doc: "done", data: "skipped", report: "skipped", final: "done" });
  });

  it("doc → data: after the doc step the next planned agent is active, then the final answer", () => {
    const afterDoc = until(T.docData, (r) => r.agent === "run_step");
    expect(liveActive(afterDoc)).toBe("data");
    expect(states(afterDoc, true)).toMatchObject({ doc: "done", data: "active", final: "idle" });
    const writing = until(T.docData, (r) => r.agent === "final");
    expect(states(writing, true)).toMatchObject({ doc: "done", data: "done", report: "skipped", final: "active" });
    expect(states(T.docData, false)).toEqual({ supervisor: "done", doc: "done", data: "done", report: "skipped", final: "done" });
  });

  it("report with approval: paused before the final answer, which runs in the approve request", () => {
    expect(states(T.report, false)).toEqual({ supervisor: "done", doc: "skipped", data: "done", report: "done", final: "idle" });
    const awaiting = message(T.report, {
      approval: { report_id: "rep_40240887a73f", title: "Q3 2026 Sales Review", preview_md: "", state: "pending" },
      done: done({ status: "awaiting_approval", total_ms: 7650 }),
    });
    expect(phaseOf(awaiting)).toBe("awaiting");
    expect(panelStatus("awaiting", T.report, awaiting)).toEqual({ text: "Report ready: waiting for your approval", tone: "wait" });
    expect(states(T.reportResume, false)).toMatchObject({ report: "done", final: "done", supervisor: "skipped" });
  });

  it("a failed step shows an error until the replanned step succeeds", () => {
    const failedStep = until(T.failedStep, (r) => r.agent === "run_step");
    expect(states(failedStep, true)).toMatchObject({ data: "error" });
    expect(liveActive(failedStep)).toBeNull(); // waiting for the supervisor to replan
    const replanning = T.failedStep.slice(0, failedStep.length + 1);
    expect(states(replanning, true)).toMatchObject({ supervisor: "active", data: "error" });
    expect(states(T.failedStep, false)).toMatchObject({ data: "done", final: "done" });
    const groups = groupsOf(T.failedStep);
    expect(groups.map((g) => g.node)).toEqual(["supervisor", "data", "supervisor", "data", "final"]);
    expect(groupInfo(groups[1])).toMatchObject({ detail: "sql_query · step 1 failed", errors: 1 });
  });

  it("a request that stops with an error marks the node that was working", () => {
    const rows: TraceRow[] = [
      ...until(T.docData, (r) => r.agent === "run_step" && r.output_summary?.startsWith("step 2") === true),
      { ...T.docData[18], step: 19, tokens_in: 0, tokens_out: 0, error: "429 Too Many Requests" },
    ];
    expect(states(rows, false, true)).toMatchObject({ data: "done", final: "error" });
    expect(panelStatus("failed", rows, message(rows, { error: "busy", done: undefined }))).toEqual({ text: "Stopped at Final answer", tone: "error" });
    expect(phaseOf(message(rows, { error: "busy", done: undefined }))).toBe("failed");
  });

  it("a fallback badge names the model that answered after a failed or skipped attempt", () => {
    expect(graphFrom(T.docData, { running: false }).nodes.data.fallback).toBe("gemini-3.5-flash-lite");
    expect(graphFrom(T.docData, { running: false }).nodes.doc.fallback).toBeNull();
    expect(graphFrom(T.fallback, { running: false }).nodes.supervisor.fallback).toBe("qwen3.8-27b");
    const data = groupsOf(T.docData)[2];
    expect(groupInfo(data)).toMatchObject({
      models: ["gpt-oss-120b", "qwen3.8-27b", "gemini-3.5-flash-lite"],
      tokens: 24288,
      ms: 12500,
      detail: "sql_query ×3 · step 2 ok",
      errors: 2,
    });
    expect(groupInfo(groupsOf(T.fallback)[0]).errors).toBe(0); // "Paced" is a skip, not an error
  });
});

describe("AgentGraph", () => {
  it("lists every node with its state and animates the connector into the active node", () => {
    const mid = until(T.docData, (r) => r.agent === "data" && r.kind === "tool");
    const { container } = render(<AgentGraph graph={graphFrom(mid, { running: true })} />);
    const items = within(screen.getByRole("list", { name: "Agent graph" })).getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual([
      "Supervisor: done", "Doc agent: done", "Data agent: active, fallback: gemini-3.5-flash-lite answered",
      "Report agent: idle", "Final answer: idle",
    ]);
    expect(screen.getByText("Data agent").closest("li")?.getAttribute("aria-current")).toBe("step");
    const line = (key: string) => container.querySelectorAll("[data-line]")[KEYS.indexOf(key)].getAttribute("data-line");
    expect([line("sv"), line("in-data"), line("in-doc"), line("bus-doc"), line("in-report"), line("in-final")]).toEqual([
      "flow", "flow", "lit", "lit", "dim", "dim",
    ]);
  });
});
const KEYS = ["sv", "bus-doc", "bus-report", "in-doc", "in-data", "in-report", "out-doc", "out-data", "out-report", "join-doc", "join-report", "in-final"];

describe("TracePanel", () => {
  it("shows a finished request: status, graph, groups and totals", () => {
    render(<TracePanel message={message(T.docData)} />);
    expect(screen.getByText("Done · 30.9 s · all checks passed")).toBeTruthy();
    expect(screen.getByText("request 3e4a0f5d")).toBeTruthy();
    const groups = [...screen.getByRole("list", { name: "Trace steps by agent" }).children];
    expect(groups.map((g) => g.querySelector("span")?.textContent)).toEqual(["Supervisor", "Doc agent", "Data agent", "Final answer"]);
    expect(screen.getByText("plan: doc → data")).toBeTruthy();
    expect(screen.getByText("doc_search ×3 · step 1 ok")).toBeTruthy();
    const tile = (label: string) => screen.getByText(label).nextElementSibling?.textContent;
    expect([tile("Total tokens"), tile("Cached"), tile("LLM / tool calls"), tile("Total time")]).toEqual(["34,112", "4,045", "10 / 6", "30.9 s"]);
    expect(screen.getByRole("button", { name: "Replay" })).toHaveProperty("disabled", false);
  });

  it("replays a finished request from GET /api/traces, one stage every 1.2 s", async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ traces: T.docData })));
    vi.stubGlobal("fetch", fetchMock);
    render(<TracePanel message={message(T.docData)} />);
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Replay" })));
    expect(fetchMock).toHaveBeenCalledWith("/api/traces?request_id=3e4a0f5d2a7c4b9e1d6f8a0b2c4d5e6f", { cache: "no-store" });

    const active = () => document.querySelector('[data-node][data-state="active"]')?.getAttribute("data-node");
    expect(active()).toBe("supervisor");
    expect(screen.getByText("Replay · Supervisor: plan: doc → data")).toBeTruthy();
    await act(async () => vi.advanceTimersByTime(STAGE_MS));
    expect(active()).toBe("doc");
    await act(async () => vi.advanceTimersByTime(STAGE_MS));
    expect(active()).toBe("data");
    expect(document.querySelector('li[aria-current="step"] span')?.textContent).toBe("Data agent"); // its trace group is highlighted
    expect(screen.getByText("replaying…")).toBeTruthy();
    await act(async () => vi.advanceTimersByTime(STAGE_MS));
    expect(active()).toBe("final");
    await act(async () => vi.advanceTimersByTime(STAGE_MS));
    expect(active()).toBeUndefined(); // finished: back to the saved result
    expect(screen.getByText("Done · 30.9 s · all checks passed")).toBeTruthy();
  });

  it("cannot replay while a request is still running", () => {
    render(<TracePanel message={message(T.docData.slice(0, 4), { pending: true, done: undefined })} />);
    expect(screen.getByRole("button", { name: "Replay" })).toHaveProperty("disabled", true);
    expect(screen.getByText("live · current request")).toBeTruthy();
    expect(screen.getByText("Doc agent: searching policies…")).toBeTruthy();
  });
});

describe("live SSE trace events drive the graph", () => {
  function Harness() {
    const chat = useChat();
    return (
      <>
        <button type="button" onClick={() => chat.send("Did any purchase orders break the procurement policy?")}>send</button>
        <TracePanel message={chat.traced} />
      </>
    );
  }

  it("updates the nodes as each trace event arrives, then shows the finished run", async () => {
    let push: (event: string, data: unknown) => void = () => {};
    let close = () => {};
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        const encoder = new TextEncoder();
        push = (event, data) => controller.enqueue(encoder.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
        close = () => controller.close();
      },
    });
    vi.stubGlobal("fetch", vi.fn(async () => new Response(stream)));
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "send" }));

    const state = (id: NodeId) => document.querySelector(`[data-node="${id}"]`)?.getAttribute("data-state");
    await waitFor(() => expect(state("supervisor")).toBe("active"));

    const sendUntil = (n: number, from: number) => T.docData.slice(from, n).forEach((r) => push("trace", r));
    sendUntil(4, 0); // plan + the doc agent's first search
    await waitFor(() => expect(state("doc")).toBe("active"));
    expect(state("data")).toBe("idle");
    expect(state("report")).toBe("idle");

    sendUntil(11, 4); // doc step done, data agent falls back to Gemini
    await waitFor(() => expect(state("data")).toBe("active"));
    expect(state("doc")).toBe("done");
    expect(screen.getByText(/gemini-3.5-flash-lite answered/)).toBeTruthy();

    sendUntil(20, 11);
    push("done", done());
    close();
    await waitFor(() => expect(screen.getByText("Done · 30.9 s · all checks passed")).toBeTruthy());
    expect([state("supervisor"), state("doc"), state("data"), state("report"), state("final")]).toEqual([
      "done", "done", "done", "skipped", "done",
    ]);
  });
});

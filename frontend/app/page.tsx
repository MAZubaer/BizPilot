"use client";

// M0 smoke-test page: one button per backend endpoint.
import { useState } from "react";
import { readSSE, type SSEEvent } from "@/lib/sse";

type TimedEvent = SSEEvent & { ms: number }; // ms = time since the request started

export default function Home() {
  const [health, setHealth] = useState("");
  const [healthBusy, setHealthBusy] = useState(false);
  const [events, setEvents] = useState<TimedEvent[]>([]);
  const [streamStatus, setStreamStatus] = useState("");
  const [streamBusy, setStreamBusy] = useState(false);

  // GET a JSON endpoint and show the result (used by both health buttons).
  async function checkJson(path: string) {
    setHealthBusy(true);
    setHealth(`GET ${path} ...`);
    try {
      const res = await fetch(path, { cache: "no-store" });
      const text = await res.text();
      try {
        setHealth(`GET ${path}\n${JSON.stringify(JSON.parse(text), null, 2)}`);
      } catch {
        setHealth(`GET ${path} -> HTTP ${res.status}\n${text}`); // not JSON (e.g. an error page)
      }
    } catch (err) {
      setHealth(`GET ${path} failed: ${String(err)}`);
    } finally {
      setHealthBusy(false);
    }
  }

  async function testStreaming() {
    setStreamBusy(true);
    setEvents([]);
    setStreamStatus("Connecting...");
    const start = performance.now();
    try {
      const res = await fetch("/api/sse-test", { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setStreamStatus("Streaming...");
      for await (const ev of readSSE(res)) {
        const ms = Math.round(performance.now() - start);
        setEvents((prev) => [...prev, { ...ev, ms }]);
      }
      setStreamStatus(`Done in ${Math.round(performance.now() - start)} ms`);
    } catch (err) {
      setStreamStatus(`Stream failed: ${String(err)}`);
    } finally {
      setStreamBusy(false);
    }
  }

  const button =
    "rounded-lg bg-blue-600 px-4 py-2 font-medium text-white hover:bg-blue-700 disabled:opacity-50";
  const panel =
    "mt-3 min-h-24 overflow-x-auto rounded-lg bg-black/5 p-3 font-mono text-sm dark:bg-white/10";

  return (
    <main className="mx-auto w-full max-w-2xl px-4 py-10">
      <h1 className="text-3xl font-bold">BizPilot</h1>
      <p className="mt-1 text-sm opacity-70">M0 smoke test: backend health and streaming</p>

      <section className="mt-8">
        <div className="flex flex-wrap gap-3">
          <button className={button} onClick={() => checkJson("/api/health")} disabled={healthBusy}>
            Check health
          </button>
          <button className={button} onClick={() => checkJson("/api/health/llm")} disabled={healthBusy}>
            Check LLM (Groq)
          </button>
        </div>
        <pre className={panel}>{health || "Health = backend is up (free). LLM = one tiny Groq call."}</pre>
      </section>

      <section className="mt-8">
        <button className={button} onClick={testStreaming} disabled={streamBusy}>
          Test streaming
        </button>
        <div className={panel}>
          {events.length === 0 && !streamStatus && "Click the button to call /api/sse-test"}
          {events.map((ev, i) => (
            <div key={i}>
              +{ev.ms} ms · {ev.event} · {ev.data}
            </div>
          ))}
          {streamStatus && <div className="mt-2 opacity-70">{streamStatus}</div>}
        </div>
        <p className="mt-2 text-xs opacity-60">
          Events should arrive about 1000 ms apart. If all 5 arrive at once, something is buffering the stream.
        </p>
      </section>
    </main>
  );
}

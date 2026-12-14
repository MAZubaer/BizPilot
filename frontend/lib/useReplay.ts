"use client";

// Replay of a finished request in the agent graph: loads its rows (GET /api/traces, else the ones
// in memory) and shows them one stage (agent group) at a time, STAGE_MS apart.

import { useEffect, useState } from "react";
import { getTraces } from "./api";
import { groupsOf, type NodeId } from "./graph";
import type { ChatMessage, TraceRow } from "./types";

export const STAGE_MS = 1200;

type Playing = { messageId: string; rows: TraceRow[]; stage: number }; // stage: 1 = first group shown

export function useReplay(message?: ChatMessage) {
  const [playing, setPlaying] = useState<Playing | null>(null);
  const stages = playing ? groupsOf(playing.rows) : [];

  // Show the next stage after STAGE_MS; one stage after the last, the replay ends.
  const stageCount = stages.length;
  useEffect(() => {
    if (!playing) return;
    const timer = setTimeout(() => {
      setPlaying((p) => (p && p.stage < stageCount ? { ...p, stage: p.stage + 1 } : null));
    }, STAGE_MS);
    return () => clearTimeout(timer);
  }, [playing, stageCount]);

  const requestId = message?.done?.request_id;
  const canReplay = Boolean(message && requestId && !message.pending && message.traces.length);

  async function start() {
    if (!message || !requestId) return;
    const saved = await getTraces(requestId).catch(() => [] as TraceRow[]);
    const rows = saved.length ? saved : message.traces;
    if (rows.length) setPlaying({ messageId: message.id, rows, stage: 1 });
  }

  // A replay belongs to the message it started on; picking another message hides it.
  const current = playing && playing.messageId === message?.id ? playing : null;
  const stage = current ? stages[current.stage - 1] : undefined;
  const view: { rows: TraceRow[]; active: NodeId | null } | null =
    current && stage ? { rows: current.rows.slice(0, stage.end), active: stage.node } : null;

  return { view, canReplay, start, stop: () => setPlaying(null) };
}

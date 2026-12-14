"use client";

// The agent graph: Supervisor → Doc / Data / Report → Final answer, standing on a tilted 3D grid
// platform that follows the pointer (CSS variables from usePointerVars, no React state). Node
// states come from lib/graph.ts; the connector into the active node shows moving dashes.
// Flat (no tilt, no depth) on touch screens and with reduced motion (globals.css).

import { NODE_IDS, NODE_NAMES, STATE_TEXT, type Graph, type NodeId, type NodeState } from "@/lib/graph";
import { usePointerVars } from "@/lib/motion";

// Layout on a 256 px high box: x in % of the width (nodes are 30.667% wide), y in px.
const LEFT = [0, 34.667, 69.333];
const MID = [15.333, 50, 84.667];
const BOX: Record<NodeId, { col: number; top: number; h: number }> = {
  supervisor: { col: 1, top: 0, h: 52 },
  doc: { col: 0, top: 96, h: 64 },
  data: { col: 1, top: 96, h: 64 },
  report: { col: 2, top: 96, h: 64 },
  final: { col: 1, top: 204, h: 52 },
};

// Each agent's colour once it has run (as on the home screen's agent team).
const COLOR: Record<NodeId, string> = {
  supervisor: "var(--text)",
  doc: "var(--violet)",
  data: "var(--cyan)",
  report: "var(--amber)",
  final: "var(--text)",
};

const LOOK: Record<NodeState, string> = {
  active: "border-cyan bg-cyan-bg shadow-node-active",
  done: "bg-panel shadow-node",
  error: "border-orange bg-orange-bg shadow-node",
  idle: "border-border bg-panel-2",
  skipped: "border-dashed border-border bg-panel-2",
};
const SUB: Record<NodeState, string> = {
  active: "text-cyan",
  done: "text-muted",
  error: "text-orange-text",
  idle: "text-dim",
  skipped: "text-dim",
};
const DEPTH: Record<NodeState, string> = { active: "40px", done: "16px", error: "16px", idle: "0px", skipped: "0px" };

type Line = "dim" | "lit" | "flow";
type Segment = { key: string; x: number; y: number; len: number; dir: "x" | "y"; rev?: boolean; line: Line };

/** The connectors and how each one looks: dim (not reached), lit (used) or flow (into the active node). */
function segments({ nodes }: Graph): Segment[] {
  const ran = (id: NodeId) => nodes[id].state === "done" || nodes[id].state === "error";
  const into = (id: NodeId): Line => (nodes[id].state === "active" ? "flow" : ran(id) ? "lit" : "dim");
  const middle = (["doc", "data", "report"] as const).map(into);
  const fromSupervisor: Line = middle.includes("flow") ? "flow" : middle.includes("lit") ? "lit" : "dim";
  const final = into("final");
  const out = (id: NodeId): Line => (ran(id) ? final : "dim"); // only agents that ran feed the answer

  return [
    { key: "sv", x: MID[1], y: 52, len: 22, dir: "y", line: fromSupervisor },
    { key: "bus-doc", x: MID[0], y: 74, len: MID[1] - MID[0], dir: "x", rev: true, line: into("doc") },
    { key: "bus-report", x: MID[1], y: 74, len: MID[2] - MID[1], dir: "x", line: into("report") },
    { key: "in-doc", x: MID[0], y: 74, len: 22, dir: "y", line: into("doc") },
    { key: "in-data", x: MID[1], y: 74, len: 22, dir: "y", line: into("data") },
    { key: "in-report", x: MID[2], y: 74, len: 22, dir: "y", line: into("report") },
    { key: "out-doc", x: MID[0], y: 160, len: 22, dir: "y", line: out("doc") },
    { key: "out-data", x: MID[1], y: 160, len: 22, dir: "y", line: out("data") },
    { key: "out-report", x: MID[2], y: 160, len: 22, dir: "y", line: out("report") },
    { key: "join-doc", x: MID[0], y: 182, len: MID[1] - MID[0], dir: "x", line: out("doc") },
    { key: "join-report", x: MID[1], y: 182, len: MID[2] - MID[1], dir: "x", rev: true, line: out("report") },
    { key: "in-final", x: MID[1], y: 182, len: 22, dir: "y", line: final },
  ];
}

function Connector({ s }: { s: Segment }) {
  const style: React.CSSProperties =
    s.dir === "y"
      ? { left: `calc(${s.x}% - 1px)`, top: s.y, width: 2, height: s.len }
      : { left: `${s.x}%`, top: s.y - 1, width: `${s.len}%`, height: 2 };
  style.background = s.line === "dim" ? "var(--border)" : "var(--cyan)";
  const flow = s.line === "flow" ? `flow-${s.dir}${s.rev ? " flow-rev" : ""}` : "";
  return <div aria-hidden className={`absolute ${flow}`} data-line={s.line} style={style} />;
}

export default function AgentGraph({ graph }: { graph: Graph }) {
  const stage = usePointerVars<HTMLDivElement>();
  return (
    <div ref={stage} className="graph-stage flex justify-center px-4 pb-7 pt-4">
      <div className="graph-3d relative h-[256px] w-[min(288px,100%)]">
        <div
          aria-hidden
          className="graph-floor absolute -inset-4 rounded-panel border border-border bg-panel-2 shadow-card"
          style={{
            backgroundImage:
              "linear-gradient(var(--grid-line) 1px, transparent 1px), linear-gradient(90deg, var(--grid-line) 1px, transparent 1px)",
            backgroundSize: "20px 20px",
          }}
        />
        {segments(graph).map((s) => (
          <Connector key={s.key} s={s} />
        ))}
        <ol aria-label="Agent graph" className="absolute inset-0" style={{ transformStyle: "preserve-3d" }}>
          {NODE_IDS.map((id) => {
            const node = graph.nodes[id];
            const box = BOX[id];
            return (
              <li
                key={id}
                data-node={id}
                data-state={node.state}
                aria-current={node.state === "active" ? "step" : undefined}
                className={`graph-node absolute flex flex-col items-center justify-center gap-0.5 rounded-tile border text-center ${LOOK[node.state]}`}
                style={
                  {
                    left: `${LEFT[box.col]}%`,
                    top: box.top,
                    width: "30.667%",
                    height: box.h,
                    "--z": DEPTH[node.state],
                    ...(node.state === "done" ? { borderColor: COLOR[id] } : {}),
                  } as React.CSSProperties
                }
              >
                <span className={`text-xs font-semibold ${node.state === "idle" || node.state === "skipped" ? "text-dim" : "text-text"}`}>
                  {NODE_NAMES[id]}
                </span>
                <span className={`font-mono text-[11px] ${SUB[node.state]}`}>
                  <span className="sr-only">: </span>
                  {STATE_TEXT[node.state]}
                </span>
                {node.fallback && (
                  <span
                    title={`A model failed; ${node.fallback} answered instead`}
                    className="absolute -top-2.5 right-1.5 rounded-full border border-amber-border bg-amber-bg px-1.5 font-mono text-[11px] leading-4 text-amber-text"
                  >
                    <span className="sr-only">, </span>fallback<span className="sr-only">: {node.fallback} answered</span>
                  </span>
                )}
              </li>
            );
          })}
        </ol>
      </div>
    </div>
  );
}

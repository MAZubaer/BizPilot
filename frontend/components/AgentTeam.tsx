"use client";

// Home screen: the four agents, their job and the model each tries first (from /api/kpis, which
// reads backend/app/config.py), plus the fallback chain.

import type { Kpis } from "@/lib/types";

// Each agent's colour: supervisor neutral, data cyan, doc violet, report amber (as in the agent graph).
const LOOK: Record<string, { tag: string; color: string; halo: string }> = {
  supervisor: { tag: "SV", color: "var(--text)", halo: "var(--cyan-glow-soft)" },
  data: { tag: "DA", color: "var(--cyan)", halo: "var(--cyan-glow-soft)" },
  doc: { tag: "DO", color: "var(--violet)", halo: "var(--violet-glow)" },
  report: { tag: "RP", color: "var(--amber)", halo: "var(--amber-glow)" },
};

const PROVIDER_NAMES: Record<string, string> = { groq: "Groq", gemini: "Gemini", cloudflare: "Cloudflare" };

/** "Groq → Qwen → Gemini → Cloudflare": the providers (and Qwen, Groq's second family) in order. */
export function chainText(chain: { provider: string; model: string }[]): string {
  const names = chain.map((c) => (c.model.startsWith("qwen") ? "Qwen" : (PROVIDER_NAMES[c.provider] ?? c.provider)));
  return [...new Set(names)].join(" → ");
}

export default function AgentTeam({ agents, style }: { agents: Kpis["agents"]; style?: React.CSSProperties }) {
  const chain = agents.team.find((a) => a.id === "data")?.chain ?? agents.team[0]?.chain ?? [];
  return (
    <section
      aria-labelledby="agent-team-title"
      className="anim-rise flex min-w-0 flex-[2_1_280px] flex-col gap-3 rounded-card border border-border bg-panel p-4 sm:p-5"
      style={style}
    >
      <h2 id="agent-team-title" className="text-lg font-semibold">Agent team</h2>
      <ul className="flex flex-col gap-3">
        {agents.team.map((a) => {
          const look = LOOK[a.id] ?? LOOK.supervisor;
          return (
            <li key={a.id} className="lift flex items-center gap-3 rounded-tile border border-border bg-panel-2 p-2.5">
              <span
                aria-hidden
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-btn border bg-panel font-mono text-xs"
                style={{ color: look.color, borderColor: look.color, boxShadow: `0 4px 0 var(--bg), 0 0 14px ${look.halo}` }}
              >
                {look.tag}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-[13px] font-semibold">{a.name}</span>
                <span className="block text-xs text-muted">{a.role}</span>
              </span>
              <span className="font-mono text-[11px] text-muted">
                <span className="sr-only">Model: </span>
                {a.model}
              </span>
            </li>
          );
        })}
      </ul>
      <p className="mt-0.5 border-t border-border pt-3 text-xs text-muted">Fallback chain: {chainText(chain)}</p>
    </section>
  );
}

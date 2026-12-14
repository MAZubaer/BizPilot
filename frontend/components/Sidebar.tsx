"use client";

// Left column (a drawer on small screens): New chat, "Try asking" samples, recent chats from this
// browser, and a short note about the fictional data.

import { useId } from "react";
import type { RecentChat } from "@/lib/storage";
import { PlusIcon } from "./Icons";
import SampleQuestions from "./SampleQuestions";

type Props = {
  samples: string[] | null;
  samplesFailed: boolean;
  busy: boolean;
  recent: RecentChat[];
  currentId: string;
  onPick: (question: string) => void;
  onNewChat: () => void;
  onOpenChat: (sessionId: string) => void;
};

const heading = "mb-1.5 px-2.5 text-[11px] font-semibold uppercase tracking-[0.1em] text-dim";

export default function Sidebar(props: Props) {
  const { samples, samplesFailed, busy, recent, currentId, onPick, onNewChat, onOpenChat } = props;
  const id = useId(); // the sidebar is rendered twice (column and drawer): keep ids unique
  return (
    <nav aria-label="Sidebar" className="flex h-full min-h-0 flex-col gap-6 overflow-y-auto px-4 py-5">
      <button
        type="button"
        onClick={onNewChat}
        className="lift flex h-11 shrink-0 items-center justify-center gap-2 rounded-btn border border-cyan-border bg-cyan-bg font-semibold text-cyan-text"
      >
        <PlusIcon className="h-4 w-4" />
        New chat
      </button>

      <section aria-labelledby={`${id}-samples`}>
        <h2 id={`${id}-samples`} className={`${heading} font-sans`}>Try asking</h2>
        <SampleQuestions questions={samples} failed={samplesFailed} disabled={busy} onPick={onPick} />
      </section>

      <section aria-labelledby={`${id}-recent`}>
        <h2 id={`${id}-recent`} className={`${heading} font-sans`}>Recent</h2>
        {recent.length === 0 ? (
          <p className="px-2.5 text-[13px] text-muted">Your chats in this browser appear here.</p>
        ) : (
          <ul className="flex flex-col gap-1">
            {recent.map((chat) => {
              const current = chat.id === currentId;
              return (
                <li key={chat.id}>
                  <button
                    type="button"
                    onClick={() => onOpenChat(chat.id)}
                    aria-current={current ? "page" : undefined}
                    title={chat.title}
                    className={`lift w-full truncate rounded-lg border px-2.5 py-2 text-left text-[13px] pointer-coarse:min-h-11 ${
                      current ? "border-border bg-raised text-text" : "border-transparent text-text-2"
                    }`}
                  >
                    {chat.title}
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section aria-labelledby={`${id}-about`} className="mt-auto rounded-tile border border-border bg-panel p-3.5">
        <h2 id={`${id}-about`} className="font-sans text-xs font-semibold">About the data</h2>
        <p className="mt-1.5 text-xs leading-relaxed text-muted">
          Nobo Industries Ltd. is a fictional Bangladeshi manufacturer: 3 divisions, 4 regions, January 2025 to
          November 2026, 3 policy documents. Amounts in BDT. &ldquo;Today&rdquo; is 30 November 2026, so
          &ldquo;last quarter&rdquo; means Q3 2026.
        </p>
        <p className="mt-2 text-[11px] text-dim">Demo project with fictional data. Not affiliated with any company.</p>
      </section>
    </nav>
  );
}

"use client";

// Command palette (Ctrl+K / ⌘K): questions (samples + past questions, fuzzy search), actions and
// recent chats. Built on cmdk (keyboard list: ↑ ↓ Enter) inside a native <dialog>, which gives
// focus trapping, Esc to close and an inert page behind it (like Drawer.tsx).
// Typing a question of your own and pressing Enter sends it: "Ask BizPilot: …" is the first item.

import { Command, defaultFilter } from "cmdk";
import { useEffect, useRef, useState } from "react";
import type { RecentChat } from "@/lib/storage";
import { SearchIcon } from "./Icons";

export type PaletteAction = { id: string; label: string; run: () => void };

type Props = {
  open: boolean;
  onClose: () => void;
  samples: string[];
  pastQuestions: string[];
  actions: PaletteAction[]; // only the ones that make sense right now
  recent: RecentChat[];
  onAsk: (question: string) => void;
  onOpenChat: (sessionId: string) => void;
};

const group =
  "[&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:pb-1.5 [&_[cmdk-group-heading]]:pt-2.5 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-[0.1em] [&_[cmdk-group-heading]]:text-dim";
const item =
  "group flex min-h-11 cursor-pointer items-center justify-between gap-2.5 rounded-btn border border-transparent px-3 py-2 text-left text-text-2 data-[selected=true]:border-cyan-border data-[selected=true]:bg-cyan-bg data-[selected=true]:text-text";

const ASK = "ask\u0000"; // value prefix of the "Ask BizPilot" item

/** cmdk's fuzzy score, except that the "Ask BizPilot" item always comes first. */
function filter(value: string, search: string, keywords?: string[]): number {
  if (value.startsWith(ASK)) return 1;
  return defaultFilter(value, search, keywords) * 0.99;
}

function EnterHint() {
  return <span className="hidden shrink-0 text-xs text-cyan group-data-[selected=true]:inline">Enter</span>;
}

export default function CommandPalette({ open, onClose, samples, pastQuestions, actions, recent, onAsk, onOpenChat }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  const [search, setSearch] = useState("");

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      dialog.showModal();
      // showModal() focuses cmdk's wrapper (tabindex -1); put the caret in the search box instead.
      dialog.querySelector<HTMLInputElement>("[cmdk-input]")?.focus();
    }
    if (!open && dialog.open) dialog.close();
  }, [open]);

  function close() {
    setSearch("");
    onClose();
  }

  function run(fn: () => void) {
    close();
    fn();
  }

  const typed = search.trim();
  const questions = [...new Set([...samples, ...pastQuestions])];

  return (
    <dialog
      ref={ref}
      aria-label="Command palette"
      onClose={close}
      onClick={(e) => e.target === ref.current && close()} // click on the backdrop
      className="m-0 h-full max-h-none w-full max-w-none bg-transparent p-0 pt-[12vh] text-text backdrop:bg-[var(--scrim)] sm:pt-24"
    >
      {open && (
        <Command
          label="Search questions and actions"
          loop
          filter={filter}
          className="anim-pop mx-auto w-[min(640px,calc(100%-32px))] overflow-hidden rounded-panel border border-cyan-border bg-panel shadow-pop"
        >
          <div className="flex items-center gap-2.5 border-b border-border px-4 py-1 has-[input:focus-visible]:outline-2 has-[input:focus-visible]:-outline-offset-2 has-[input:focus-visible]:outline-cyan">
            <SearchIcon className="h-4 w-4 shrink-0 text-cyan" />
            <Command.Input
              value={search}
              onValueChange={setSearch}
              placeholder="Search questions and actions, or type a question…"
              className="h-11 min-w-0 flex-1 bg-transparent text-[15px] text-text outline-none placeholder:text-muted"
              maxLength={1000}
            />
            <button
              type="button"
              onClick={close}
              className="rounded-md border border-border-strong px-2 py-0.5 font-mono text-[11px] text-muted pointer-coarse:min-h-11 pointer-coarse:min-w-11"
            >
              Esc<span className="sr-only"> (close)</span>
            </button>
          </div>

          <Command.List className="max-h-[min(60vh,440px)] overflow-y-auto p-2">
            <Command.Empty className="px-3 py-6 text-center text-sm text-muted">Nothing found.</Command.Empty>

            {typed && (
              <Command.Group heading="Ask" className={group}>
                <Command.Item value={ASK + typed} onSelect={() => run(() => onAsk(typed))} className={item}>
                  <span className="min-w-0 truncate">
                    <span className="text-cyan">Ask BizPilot:</span> {typed}
                  </span>
                  <EnterHint />
                </Command.Item>
              </Command.Group>
            )}

            <Command.Group heading="Questions" className={group}>
              {questions.map((q) => (
                <Command.Item key={q} value={q} onSelect={() => run(() => onAsk(q))} className={item}>
                  <span className="min-w-0">{q}</span>
                  <EnterHint />
                </Command.Item>
              ))}
            </Command.Group>

            <Command.Group heading="Actions" className={group}>
              {actions.map((a) => (
                <Command.Item key={a.id} value={a.label} onSelect={() => run(a.run)} className={item}>
                  <span className="min-w-0">{a.label}</span>
                  <EnterHint />
                </Command.Item>
              ))}
            </Command.Group>

            {recent.length > 0 && (
              <Command.Group heading="Recent chats" className={group}>
                {recent.map((c, i) => (
                  <Command.Item
                    key={c.id}
                    value={`recent ${i + 1}: ${c.title}`}
                    onSelect={() => run(() => onOpenChat(c.id))}
                    className={item}
                  >
                    <span className="min-w-0 truncate">{c.title}</span>
                    <EnterHint />
                  </Command.Item>
                ))}
              </Command.Group>
            )}
          </Command.List>

          <div className="flex gap-4 border-t border-border px-4 py-2.5 font-mono text-[11px] text-dim" aria-hidden>
            <span>↑↓ move</span>
            <span>Enter run</span>
            <span>Esc close</span>
          </div>
        </Command>
      )}
    </dialog>
  );
}

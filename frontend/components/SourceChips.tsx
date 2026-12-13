"use client";

// Policy sources of an answer. Chips for the sections the answer cites; the other sections the
// doc agent searched sit under a collapsed "Other sections searched (N)". Click a chip to read its
// snippet. Snippets are document text, shown as plain text (never as markdown or HTML).

import { useId, useState } from "react";
import type { Source } from "@/lib/types";
import { ChevronIcon, DocIcon } from "./Icons";

const key = (s: Source) => `${s.doc_name}|${s.section}`;

export default function SourceChips({ sources }: { sources: Source[] }) {
  const [open, setOpen] = useState<string | null>(null);
  const snippetId = `${useId()}-snippet`;
  if (!sources.length) return null;

  const cited = sources.filter((s) => s.cited !== false);
  const others = sources.filter((s) => s.cited === false);
  const current = sources.find((s) => key(s) === open);

  const chips = (list: Source[]) => (
    <ul className="flex flex-wrap gap-2">
      {list.map((s) => {
        const isOpen = key(s) === open;
        return (
          <li key={key(s)}>
            <button
              type="button"
              onClick={() => setOpen(isOpen ? null : key(s))}
              aria-expanded={isOpen}
              aria-controls={snippetId}
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                isOpen
                  ? "border-accent-text bg-accent-soft text-accent-text"
                  : "border-border bg-surface text-fg hover:bg-surface-2"
              }`}
            >
              <DocIcon className="h-3.5 w-3.5" />
              {s.doc_name} · §{s.section}
              <ChevronIcon className={`h-3 w-3 transition-transform ${isOpen ? "rotate-90" : ""}`} />
            </button>
          </li>
        );
      })}
    </ul>
  );

  return (
    <div className="mt-1 flex flex-col gap-2">
      {cited.length > 0 && (
        <div>
          <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted">Sources</p>
          {chips(cited)}
        </div>
      )}
      {others.length > 0 && (
        <details className="group text-sm">
          <summary className="w-fit cursor-pointer rounded-md px-1 text-xs font-medium text-muted hover:text-fg">
            Other sections searched ({others.length})
          </summary>
          <div className="mt-2">{chips(others)}</div>
        </details>
      )}
      <div id={snippetId} aria-live="polite">
        {current && (
          <blockquote className="rounded-lg border border-border bg-surface-2 p-3 text-sm">
            <p className="font-medium text-fg">
              {current.doc_name}, Section {current.section}
              {current.title ? `: ${current.title}` : ""}
              {current.cited === false && <span className="font-normal text-muted"> (searched, not cited)</span>}
            </p>
            <p className="mt-1 whitespace-pre-line text-muted">{current.snippet || "No excerpt available."}</p>
          </blockquote>
        )}
      </div>
    </div>
  );
}

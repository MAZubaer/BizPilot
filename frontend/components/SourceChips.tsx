"use client";

// Policy sources of an answer: one chip per document section; click a chip to read its snippet.
// Snippets are document text, shown as plain text (never as markdown or HTML).

import { useId, useState } from "react";
import type { Source } from "@/lib/types";
import { ChevronIcon, DocIcon } from "./Icons";

export default function SourceChips({ sources }: { sources: Source[] }) {
  const [open, setOpen] = useState<number | null>(null);
  const baseId = useId();
  if (!sources.length) return null;
  const current = open === null ? null : sources[open];

  return (
    <div className="mt-1">
      <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted">Sources</p>
      <ul className="flex flex-wrap gap-2">
        {sources.map((s, i) => (
          <li key={`${s.doc_name}-${s.section}-${i}`}>
            <button
              type="button"
              onClick={() => setOpen(open === i ? null : i)}
              aria-expanded={open === i}
              aria-controls={`${baseId}-snippet`}
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                open === i
                  ? "border-accent-text bg-accent-soft text-accent-text"
                  : "border-border bg-surface text-fg hover:bg-surface-2"
              }`}
            >
              <DocIcon className="h-3.5 w-3.5" />
              {s.doc_name} · §{s.section}
              <ChevronIcon className={`h-3 w-3 transition-transform ${open === i ? "rotate-90" : ""}`} />
            </button>
          </li>
        ))}
      </ul>
      <div id={`${baseId}-snippet`} aria-live="polite">
        {current && (
          <blockquote className="mt-2 rounded-lg border border-border bg-surface-2 p-3 text-sm">
            <p className="font-medium text-fg">
              {current.doc_name}, Section {current.section}
              {current.title ? `: ${current.title}` : ""}
            </p>
            <p className="mt-1 whitespace-pre-line text-muted">{current.snippet || "No excerpt available."}</p>
          </blockquote>
        )}
      </div>
    </div>
  );
}

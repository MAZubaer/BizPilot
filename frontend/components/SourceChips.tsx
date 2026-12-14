"use client";

// Policy sources of an answer, as violet chips. Chips for the sections the answer cites; the
// other sections the doc agent searched sit under a collapsed "Other sections searched (N)".
// Click a chip to read its snippet inline. Snippets are document text, shown as plain text
// (never as markdown or HTML).

import { useId, useState } from "react";
import type { Source } from "@/lib/types";
import { DocIcon } from "./Icons";

const key = (s: Source) => `${s.doc_name}|${s.section}`;

export default function SourceChips({ sources }: { sources: Source[] }) {
  const [open, setOpen] = useState<string | null>(null);
  const snippetId = `${useId()}-snippet`;
  if (!sources.length) return null;

  const cited = sources.filter((s) => s.cited !== false);
  const others = sources.filter((s) => s.cited === false);
  const current = sources.find((s) => key(s) === open);

  const chips = (list: Source[], label: string) => (
    <ul className="flex flex-wrap gap-2" aria-label={label}>
      {list.map((s) => {
        const isOpen = key(s) === open;
        return (
          <li key={key(s)}>
            <button
              type="button"
              onClick={() => setOpen(isOpen ? null : key(s))}
              aria-expanded={isOpen}
              aria-controls={snippetId}
              className={`lift inline-flex min-h-8 items-center gap-1.5 rounded-full pointer-coarse:min-h-11 border bg-violet-bg px-3 text-xs font-medium text-violet-text ${
                isOpen ? "border-violet shadow-[0_0_18px_var(--violet-glow)]" : "border-violet-border"
              }`}
            >
              <DocIcon className="h-3.5 w-3.5" />
              {s.doc_name} · §{s.section}
            </button>
          </li>
        );
      })}
    </ul>
  );

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-start gap-2">
        {cited.length > 0 && chips(cited, "Cited sources")}
        {others.length > 0 && (
          <details className="group">
            <summary className="lift inline-flex min-h-8 cursor-pointer pointer-coarse:min-h-11 list-none items-center rounded-full border border-border px-3 text-xs text-muted hover:text-text [&::-webkit-details-marker]:hidden">
              Other sections searched ({others.length})
            </summary>
            <div className="mt-2">{chips(others, "Other sections searched")}</div>
          </details>
        )}
      </div>
      <div id={snippetId} aria-live="polite">
        {current && (
          <blockquote className="anim-rise rounded-tile border border-violet-border bg-violet-bg px-3.5 py-3 text-[13px] text-violet-text [animation-duration:0.25s]">
            <p className="font-semibold">
              {current.doc_name}, Section {current.section}
              {current.title ? `: ${current.title}` : ""}
              {current.cited === false && <span className="font-normal opacity-80"> (searched, not cited)</span>}
            </p>
            <p className="mt-1 whitespace-pre-line">{current.snippet || "No excerpt available."}</p>
          </blockquote>
        )}
      </div>
    </div>
  );
}

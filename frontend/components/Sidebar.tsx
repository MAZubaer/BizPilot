"use client";

// Left column: New chat, about the (fictional) data, sample questions.

import { useId } from "react";
import { PlusIcon } from "./Icons";
import SampleQuestions from "./SampleQuestions";

type Props = {
  samples: string[] | null;
  samplesFailed: boolean;
  busy: boolean;
  onPick: (question: string) => void;
  onNewChat: () => void;
};

export default function Sidebar({ samples, samplesFailed, busy, onPick, onNewChat }: Props) {
  const id = useId(); // the sidebar is rendered twice (column and drawer): keep ids unique
  return (
    <nav aria-label="Sidebar" className="flex h-full min-h-0 flex-col gap-6 overflow-y-auto p-4">
      <button
        type="button"
        onClick={onNewChat}
        className="inline-flex items-center justify-center gap-2 rounded-lg border border-border bg-surface px-3 py-2 text-sm font-semibold text-fg hover:bg-surface-2"
      >
        <PlusIcon className="h-4 w-4" />
        New chat
      </button>

      <section aria-labelledby={`${id}-about`}>
        <h2 id={`${id}-about`} className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">
          About the data
        </h2>
        <div className="space-y-2 text-sm text-fg">
          <p>
            <strong className="font-semibold">Nobo Industries Ltd.</strong> is a fictional Bangladeshi
            manufacturer with three divisions: Building Materials, Textiles and Consumer Goods.
          </p>
          <ul className="list-disc space-y-0.5 pl-5 text-muted">
            <li>Sales and targets in Dhaka, Chattogram, Khulna and Sylhet</li>
            <li>Purchase orders and suppliers</li>
            <li>Procurement, travel and expense, and leave policies</li>
            <li>January 2025 to November 2026, in BDT (taka)</li>
          </ul>
          <p className="text-muted">&ldquo;Today&rdquo; is 30 November 2026, so &ldquo;last quarter&rdquo; means Q3 2026.</p>
        </div>
      </section>

      <section aria-labelledby={`${id}-samples`}>
        <h2 id={`${id}-samples`} className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">
          Sample questions
        </h2>
        <SampleQuestions variant="list" questions={samples} failed={samplesFailed} disabled={busy} onPick={onPick} />
      </section>
    </nav>
  );
}

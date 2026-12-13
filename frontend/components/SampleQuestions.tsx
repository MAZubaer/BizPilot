"use client";

// Example questions (from GET /api/samples). "cards" on the empty chat screen, "list" in the sidebar.

type Props = {
  questions: string[] | null; // null = still loading
  failed?: boolean;
  disabled: boolean;
  onPick: (question: string) => void;
  variant: "cards" | "list";
};

export default function SampleQuestions({ questions, failed, disabled, onPick, variant }: Props) {
  if (failed) return <p className="text-sm text-muted">Sample questions could not be loaded.</p>;
  if (!questions) return <p className="text-sm text-muted">Loading sample questions…</p>;

  const cards = variant === "cards";
  return (
    <ul className={cards ? "grid gap-2 sm:grid-cols-2" : "flex flex-col gap-1"}>
      {questions.map((q) => (
        <li key={q}>
          <button
            type="button"
            disabled={disabled}
            onClick={() => onPick(q)}
            className={
              cards
                ? "h-full w-full rounded-xl border border-border bg-surface px-4 py-3 text-left text-sm text-fg shadow-sm transition-colors hover:border-accent-text hover:bg-accent-soft disabled:opacity-50"
                : "w-full rounded-lg px-2.5 py-2 text-left text-sm text-fg hover:bg-surface-2 disabled:opacity-50"
            }
          >
            {q}
          </button>
        </li>
      ))}
    </ul>
  );
}

"use client";

// Example questions (from GET /api/samples) in the sidebar's "Try asking" list.

type Props = {
  questions: string[] | null; // null = still loading
  failed?: boolean;
  disabled: boolean;
  onPick: (question: string) => void;
};

export default function SampleQuestions({ questions, failed, disabled, onPick }: Props) {
  if (failed) return <p className="px-2.5 text-[13px] text-muted">Sample questions could not be loaded.</p>;
  if (!questions) return <p className="px-2.5 text-[13px] text-muted">Loading sample questions…</p>;
  return (
    <ul className="flex flex-col gap-1">
      {questions.map((q) => (
        <li key={q}>
          <button
            type="button"
            disabled={disabled}
            onClick={() => onPick(q)}
            className="lift w-full rounded-lg border pointer-coarse:min-h-11 border-transparent px-2.5 py-2 text-left text-[13px] leading-snug text-text-2 hover:bg-panel disabled:cursor-not-allowed disabled:opacity-50"
          >
            {q}
          </button>
        </li>
      ))}
    </ul>
  );
}
